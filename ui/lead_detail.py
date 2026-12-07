"""Lead detail and approval tab: read top to bottom as Issue -> Recommendation -> Evidence -> Checks -> Decision."""
from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from lead_engine.ai import check_draft, critique_draft, draft_customer_message, judge_explanation, rewrite_explanation
from lead_engine.signals import build_signals
from lead_engine.store import MIN_REASON

from . import agent_trace
from .help_popover import agent_help

KIND = {  # label, icon
    "TELEMATICS": ("Telematics alert", "📡"), "INSPECTION": ("Inspection", "🔍"), "REPAIR_ORDER": ("Repair order", "🔧"),
    "QUOTE": ("Quote", "💬"), "ENGAGEMENT": ("Customer contact", "📞"), "MAINTENANCE_DUE": ("Maintenance due", "🗓️"),
    "CONTRACT_WINDOW": ("Service contract", "📄"),
}
RULE_ICON = {"PASS": "✅", "INFO": "ℹ️", "SUPPRESS": "🚫", "REVIEW": "🟠", "DEFER": "⏳", "FAIL": "❌"}
BAND_COLOR = {"High": "red", "Medium": "orange", "Low": "gray"}
FACTORS = [("severity", "Severity"), ("corroboration", "Corroboration"), ("value", "Value"),
           ("urgency", "Urgency"), ("recency", "Recency")]


def _factor_max(cfg, key: str) -> int:
    s = cfg.scoring
    return {"severity": max(s["severity"].values()), "corroboration": s["corroboration"]["three_plus"],
            "value": s["value_max"], "urgency": s["urgency"], "recency": s["recency"]["within_7"]}[key]


def _status(store, opp: str) -> tuple[str, dict | None]:
    row = next((a for a in store.table("approvals") if a["opportunity_id"] == opp), None)
    return (row["decision"] if row else "PENDING"), row


def _pick_label(d, rank: int) -> str:
    return f"#{rank}  {d.asset_id} · {d.customer_name} · {d.subsystem} · {d.band} {d.score}{' · URGENT' if d.urgent else ''}"


def _tag(agent: str, effort: str) -> None:
    st.caption(f":material/smart_toy: Produced by **{agent}** · {effort}")


def _structured_explanation(d, lc, evidence, offer) -> None:
    """BR15 explanation as sections, each tagged with the agent that produced it and how much it did."""
    rr = d.rule_results
    flagged = [x for x in rr if x.result not in ("PASS", "INFO")]
    cited = sum(1 for i in d.signal_ids if i in d.explanation)
    m = st.columns(4)
    m[0].metric("A3 Signal Correlator", f"{len(d.signal_ids)} records", f"{len({s.kind for s in evidence})} source types", delta_color="off")
    m[1].metric("A4 Rules Engine", f"{len(rr)} rules", f"{len(flagged)} flagged" if flagged else "all passed", delta_color="off")
    m[2].metric("A5 Scoring Agent", f"{d.score}/100", d.band, delta_color="off")
    m[3].metric("A6 Explainer", f"{len(d.explanation.split())} words", f"cites {cited}/{len(d.signal_ids)} records", delta_color="off")

    with st.container(border=True):
        st.markdown(f"**Lead {d.opportunity_id}** · {d.band} priority ({d.score})")
        st.markdown(f"{lc.asset['model']} **{d.asset_id}** · owned by {d.customer_id} {d.customer_name} · "
                    f"{lc.asset['operational_status']}/{lc.asset['ownership_status']} · {lc.asset['hours_best']:,} hours · installed {lc.asset['install_date']:%d %b %Y}")
        st.markdown(f"**Why:** {d.reason}")
        _tag("A6 Explainer", "summary written from the decision")

    with st.container(border=True):
        st.markdown("**Evidence**")
        st.dataframe(pd.DataFrame([{"Date": s.date.date(), "Record": s.signal_id,
                                    "Type": KIND.get(s.kind, (s.kind, ""))[0], "What happened": s.summary}
                                   for s in sorted(evidence, key=lambda x: x.date)]), hide_index=True,
                     column_config={"What happened": st.column_config.TextColumn(width="large")})
        st.markdown("**Why they belong together (BR04):** same machine and subsystem, linked within the 45-day rolling window, "
                    "or as earlier quotes re-engaged under BR06/BR07.")
        _tag("A3 Signal Correlator", f"combined {len(d.signal_ids)} records into one cluster")

    with st.container(border=True):
        st.markdown("**Rules checked**")
        st.dataframe(pd.DataFrame([{"": RULE_ICON.get(x.result, ""), "Rule": x.rule_id, "Result": x.result.title(), "Why": x.reason}
                                   for x in rr]), hide_index=True, column_config={"Why": st.column_config.TextColumn(width="large")})
        _tag("A4 Rules Engine", f"{len(rr)} results, {len(flagged)} needing attention")

    with st.container(border=True):
        st.markdown(f"**Recommended action:** {d.offer_id} {offer.get('offer_name', '')}")
        st.markdown(d.offer_note)
        if d.secondary_offers:
            st.markdown("**Also consider:** " + "; ".join(d.secondary_offers))
        if offer.get("important_limitation"):
            st.markdown(f"**Limitation to state:** {offer['important_limitation']}")
        _tag("A5 Scoring Agent", f"score {d.score}, offer chosen from the rules")

    with st.container(border=True):
        st.markdown(f"**Approval needed:** {' + '.join(d.approvals_required)} at {d.dealer_id} {d.dealer_name} before any customer contact.")
        _tag("Human approval gate", "no agent contacts a customer; a person decides")


def _show_judge(jg: dict) -> None:
    """Judge result as a scorecard: verdict, the four BR15 checks, GPT-4o's findings, and the agent's effort."""
    det, ai = jg["deterministic"], jg["ai"]
    ok = lambda v: "✅" if v else ("➖" if v is None else "❌")  # noqa: E731
    if ai and "error" not in ai:
        passed = ai.get("verdict") == "pass" and det["cites_all_records"]
        (st.success if passed else st.error)(f"**Verdict: {'PASS' if passed else 'FAIL'}** · {ai.get('comment', '')}")
    elif ai:
        st.error(f"GPT-4o review failed ({ai['error']}). The deterministic checks below still ran.")
    else:
        st.warning(f"{jg['note']}. Only the deterministic checks ran.")
    m = st.columns(3)
    m[0].metric("Agent", "A11 Judge")
    m[1].metric("Time", f"{jg.get('secs', 0):.1f}s")
    m[2].metric("Clarity", f"{ai.get('clarity', '-')}/5" if ai and "error" not in ai else "-")
    st.markdown("**BR15 checklist (deterministic, always runs)**")
    for key, label in (("cites_all_records", "Cites every source record ID"), ("cites_dates", "Gives the date of every record"),
                       ("explains_grouping", "Explains why the records belong together"), ("states_rules", "States the rules and suppressions checked"),
                       ("states_approval", "Names the required human approval")):
        extra = f" (missing: {', '.join(det['missing_records'])})" if key == "cites_all_records" and det["missing_records"] else ""
        st.markdown(f"{ok(det.get(key))} {label}{extra}")
    if ai and "error" not in ai:
        st.markdown("**GPT-4o review (compares each claim with the source records and rule results)**")
        for key, label in (("cites_all_records", "Every record is cited"), ("states_rules", "Rules are stated"), ("states_approval", "Approval is stated")):
            st.markdown(f"{ok(ai.get(key))} {label}")
        claims = ai.get("unsupported_claims") or []
        st.markdown(f"{ok(not claims)} " + ("No unsupported claims" if not claims else "Unsupported claims: " + "; ".join(map(str, claims))))
    with st.expander("Raw judge output"):
        st.json({"deterministic_checks": det, "gpt4o_review": ai})


def _draft_critic(ctx: dict, d, lc, opp: str) -> None:
    """Second opinion on the draft currently in the edit box, before anyone approves it.

    It reads the text as edited, not the text the writer produced, because the edited version is
    what a person would actually send.
    """
    text = st.session_state.get(f"dt-{opp}", "")
    det = check_draft(text, d, lc)
    if det["problems"]:
        st.error("Blocked by the draft guard: " + "; ".join(det["problems"]), icon=":material/block:")
    if st.button("Check this draft (second opinion)", key=f"crit-{opp}", icon=":material/rate_review:",
                 help="A separate GPT-4o call that only reviews. It never rewrites, and it cannot send."):
        with st.spinner("Reviewing the draft against the facts..."):
            st.session_state[f"cr-{opp}"] = critique_draft(text, d, lc, ctx["llm"])
    result = st.session_state.get(f"cr-{opp}")
    if not result:
        return
    verdict, ai = result["verdict"], result.get("ai") or {}
    (st.success if verdict == "send" else st.warning)(
        ("Ready to send, in the critic's view." if verdict == "send" else "The critic would revise this first.")
        + f" · {result['note']}", icon=":material/check:" if verdict == "send" else ":material/edit_note:")
    problems = list(result["deterministic"]["problems"]) + [str(p) for p in (ai.get("problems") or [])]
    if problems:
        st.markdown("\n".join(f"- {p}" for p in problems))
    if ai.get("comment"):
        st.caption(str(ai["comment"]))
    st.caption("The critic advises. The checks above it block. Neither can send anything.")


def render(ctx: dict, leads: pd.DataFrame) -> None:
    r, store, llm = ctx["r"], ctx["store"], ctx["llm"]
    user, role, cfg = ctx["user"], ctx["role"], ctx["r"].cfg

    if leads.empty:
        st.info("No leads for this dealer.")
        return

    # ------------------------------------------------------------ picker
    by_id = {d.opportunity_id: d for d in r.leads}
    ranked = [(int(row["rank"]), by_id[row["opportunity_id"]]) for _, row in leads.iterrows()]
    f1, f2 = st.columns([3, 2])
    show = f2.radio("Show", ["All", "Awaiting decision", "Urgent only"], horizontal=True)
    if show == "Awaiting decision":
        ranked = [(k, d) for k, d in ranked if _status(store, d.opportunity_id)[0] == "PENDING"]
    elif show == "Urgent only":
        ranked = [(k, d) for k, d in ranked if d.urgent]
    if not ranked:
        st.info("No leads match this filter.")
        return
    labels = {_pick_label(d, k): d.opportunity_id for k, d in ranked}
    opp = labels[f1.selectbox("Lead", list(labels))]
    d = by_id[opp]
    lc = r.ontology.machine_context(d.asset_id)
    offers = r.ds.offers.set_index("offer_id").to_dict("index")
    offer = offers.get(d.offer_id, {})
    sigs = {s.signal_id: s for s in build_signals(lc, cfg)}
    evidence = [sigs[i] for i in d.signal_ids if i in sigs]
    status, appr = _status(store, opp)

    # ------------------------------------------------------------ header
    with st.container(border=True):
        h1, h2 = st.columns([4, 1])
        with h1:
            st.markdown(f"### {lc.asset['model']} ({d.asset_id}) · {d.subsystem}")
            st.markdown(f"**{d.customer_name}** ({d.customer_id}) · routed to **{d.dealer_id} {d.dealer_name}** · "
                        f"{lc.asset['hours_best']:,} hours · installed {lc.asset['install_date']:%b %Y}")
            from .machines_view import LABEL, MEANING
            st.markdown(f"**Outcome:** :green-badge[{LABEL.get(d.outcome, (d.outcome,))[0]}] "
                        f"{MEANING.get(d.outcome, '')}. **Reason:** {d.reason}")
            b = st.columns([1, 1, 1, 3])
            b[0].badge(f"{d.band} priority", color=BAND_COLOR.get(d.band, "gray"))
            if d.urgent:
                b[1].badge("URGENT", color="red", icon=":material/priority_high:")
            b[2].badge({"PENDING": "Awaiting decision", "APPROVED": "Approved", "REJECTED": "Rejected"}[status],
                       color={"PENDING": "orange", "APPROVED": "green", "REJECTED": "gray"}[status])
        with h2:
            st.metric("Score", f"{d.score}/100")

    # ------------------------------------------------------------ agent trace (who did what to produce this lead)
    agent_trace.show(agent_trace.lead_steps(r, d, lc, evidence, status, appr, st.session_state),
                     title="Agent trace: how this lead was produced", expanded=False,
                     caption="Rebuilt from the engine's actual results for this lead. Scores, rules and routing are deterministic; GPT-4o only writes text.")

    # ------------------------------------------------------------ issue | recommendation | priority
    c_issue, c_rec, c_pri = st.columns([5, 5, 3])
    with c_issue:
        with st.container(border=True):
            st.markdown("#### :red[The issue]")
            st.markdown(f"**{d.reason}**")
            by_kind: dict[str, list] = {}
            for s in sorted(evidence, key=lambda x: x.date):
                by_kind.setdefault(s.kind, []).append(s)
            for kind, items in by_kind.items():
                label, icon = KIND.get(kind, (kind, "•"))
                last = items[-1]
                more = f" (+{len(items) - 1} earlier)" if len(items) > 1 else ""
                st.markdown(f"{icon} **{label}**{more}: {last.summary} · *{last.date:%d %b}*")
            if not evidence:
                st.caption("See the explanation below for the evidence behind this lead.")

    with c_rec:
        with st.container(border=True):
            st.markdown("#### :green[Recommended action]")
            st.markdown(f"**{d.offer_id} · {offer.get('offer_name', '')}**")
            st.markdown(d.offer_note)
            contact = lc.consent
            ch = [n for n, ok in (("email", contact.get("email_permitted")), ("phone", contact.get("phone_permitted"))) if ok]
            st.markdown(f"**Contact:** {contact.get('primary_contact', '-')} by {' or '.join(ch) if ch else 'no direct channel'}")
            st.markdown(f"**Approval needed:** {' + '.join(d.approvals_required)}")
            if d.secondary_offers:
                st.markdown("**Also consider:** " + "; ".join(d.secondary_offers))
            if offer.get("important_limitation"):
                st.warning(f"Tell the customer: {offer['important_limitation']}", icon="⚠️")
            if "Account manager" in d.approvals_required:
                st.warning("Account Manager Only customer: only the account manager can approve (BR03).", icon="🔒")

    with c_pri:
        with st.container(border=True):
            st.markdown("#### Priority")
            st.progress(min(d.score, 100) / 100, text=f"{d.band} · {d.score}")
            for key, name in FACTORS:
                val, mx = d.score_breakdown.get(key, 0), _factor_max(cfg, key)
                st.progress(min(val / mx, 1.0) if mx else 0.0, text=f"{name} {val}/{mx}")

    # ------------------------------------------------------------ evidence + checks
    t_ev, t_chk, t_exp, t_ai = st.tabs(["Evidence timeline", "Rules checked", "Explanation (BR15)", "AI assistance"])
    with t_ev:
        if evidence:
            st.caption("Every record below is combined into this one lead (BR04). IDs are the source-system record IDs.")
            st.dataframe(pd.DataFrame([{
                "Date": s.date.date(), "Type": f"{KIND.get(s.kind, (s.kind, ''))[1]} {KIND.get(s.kind, (s.kind, ''))[0]}",
                "Record": s.signal_id, "What happened": s.summary} for s in sorted(evidence, key=lambda x: x.date)]),
                hide_index=True, column_config={"What happened": st.column_config.TextColumn(width="large")})
        else:
            st.info("Evidence detail is not available for this lead; see the explanation tab.")
    with t_chk:
        issues = [x for x in d.rule_results if x.result not in ("PASS", "INFO")]
        if issues:
            st.markdown("**Needs attention**")
            for x in issues:
                st.warning(f"{RULE_ICON.get(x.result, '')} **{x.rule_id} {x.result.title()}**: {x.reason}")
        else:
            st.success("No suppressions or reviews triggered: every gate passed.")
        st.dataframe(pd.DataFrame([{"": RULE_ICON.get(x.result, ""), "Rule": x.rule_id, "Result": x.result.title(),
                                    "Why": x.reason, "Records": ", ".join(x.record_ids)} for x in d.rule_results]),
                     hide_index=True, column_config={"Why": st.column_config.TextColumn(width="large")})
    with t_exp:
        v1, v2 = st.columns([12, 1], vertical_alignment="bottom")
        view = v1.radio("Version", ["Structured (BR15)", "GPT-4o rewrite", "Plain text"], horizontal=True, key=f"v-{opp}")
        if view == "GPT-4o rewrite":
            with v2:
                agent_help("rewrite", store, cfg)
            key = f"rw-{opp}"
            if key not in st.session_state:
                t0 = time.perf_counter()
                with st.spinner("Asking GPT-4o..."):
                    st.session_state[key] = rewrite_explanation(d.explanation, llm)
                st.session_state[key]["secs"] = time.perf_counter() - t0
            res = st.session_state[key]
            with st.container(border=True):
                g = st.columns([3, 2, 2, 2, 1.4], vertical_alignment="center")
                g[0].markdown("**A9 Explanation Rewriter**")
                g[0].caption("AI assistant · GPT-4o")
                g[1].markdown(f"**{res.get('attempts', 1) if llm.configured else 0}** model call(s)")
                g[2].markdown(f"**{res.get('secs', 0):.1f}s**")
                g[3].badge("Guard passed" if res["ai"] else "Fell back", color="green" if res["ai"] else "orange",
                           icon=":material/verified:" if res["ai"] else ":material/shield:")
                if g[4].button("Retry", key=f"rwr-{opp}", icon=":material/refresh:", disabled=not llm.configured):
                    del st.session_state[key]
                    st.rerun()
            if res["ai"]:
                st.success(res["note"], icon=":material/check_circle:")
                st.markdown(res["text"])
            else:
                st.warning(res["note"] + ". The structured version below is built from the same facts, so nothing is lost.",
                           icon=":material/info:")
                _structured_explanation(d, lc, evidence, offer)
        elif view == "Plain text":
            st.caption("Copy-friendly BR15 text, exactly as the Explainer (A6) wrote it.")
            st.code(d.explanation, language=None, wrap_lines=True)
        else:
            _structured_explanation(d, lc, evidence, offer)
    with t_ai:
        a1, a2 = st.columns(2)
        with a1:
            bd, hd = st.columns([8, 1])
            with hd:
                agent_help("draft", store, cfg)
            if bd.button("Draft customer message (GPT-4o)", key=f"draft-{opp}"):
                with st.spinner("Drafting..."):
                    st.session_state[f"dr-{opp}"] = draft_customer_message(d, lc, offer, llm)
            if f"dr-{opp}" in st.session_state:
                dr = st.session_state[f"dr-{opp}"]
                st.caption(f"Channel: {dr.get('channel', '-')} · {dr['note']} · draft only, never sent")
                st.text_area("Draft (edit before use)", dr["text"], height=220, key=f"dt-{opp}")
                _draft_critic(ctx, d, lc, opp)
        with a2:
            bj, hj = st.columns([8, 1])
            with hj:
                agent_help("judge", store, cfg)
            if bj.button("Review explanation (LLM-as-a-judge)", key=f"judge-{opp}"):
                with st.spinner("Reviewing..."):
                    st.session_state[f"jg-{opp}"] = judge_explanation(d, llm, evidence)
            if f"jg-{opp}" in st.session_state:
                _show_judge(st.session_state[f"jg-{opp}"])

    # ------------------------------------------------------------ decision
    with st.container(border=True):
        st.markdown("#### Your decision")
        draft_text = st.session_state.get(f"dt-{opp}")
        # Who is acting comes from the context, not from the two sidebar boxes. In the demo that
        # principal is openly unauthenticated; behind real sign-in it is the signed-in person.
        actor = ctx["principal"]
        if appr:
            who = f"{appr['approver']} ({appr['approver_role']}) on {appr['decided_at'][:16].replace('T', ' ')}"
            (st.success if status == "APPROVED" else st.info)(
                f"{status.title()} by {who}." + (f" Reason: {appr['reason']}" if appr["reason"] else ""))
            if appr.get("payload_sha"):
                covers = store.approval_covers(opp, draft_text or "")
                if covers:
                    st.caption(":material/verified: The approval covers exactly the wording in the draft box above.")
                else:
                    st.warning("The draft above is **not** the wording that was approved. Approve again before "
                               "sending it.", icon=":material/edit_note:")
        else:
            st.caption("No customer is contacted until this lead is approved. Rejecting needs a reason, which feeds scoring review.")
        needs_am = "Account manager" in d.approvals_required
        # The draft guard decides whether this wording may be approved at all, not just whether
        # to show a warning. Approving binds the approval to this exact text, so approving text
        # the guard rejects would record a price, an internal ID or an unbacked promise as
        # reviewed and cleared. An empty box is a lead approved without a message, which is fine.
        blocking = check_draft(draft_text, d, lc)["problems"] if (draft_text or "").strip() else []
        if blocking:
            st.error("This draft cannot be approved until it is fixed: " + "; ".join(blocking),
                     icon=":material/block:")
        # Changing a decision is allowed, but deliberately. The store enforces every rule below;
        # the screen only makes them visible so nobody has to learn them from an error.
        trail = store.history("approvals", opp)
        if len(trail) > 1:
            with st.expander(f"Decision history ({len(trail)} entries)", icon=":material/history:"):
                st.dataframe(pd.DataFrame([{"When": t["decided_at"][:16].replace("T", " "), "Decision": t["decision"],
                                            "By": f"{t['approver']} ({t['approver_role']})", "Reason": t["reason"] or "-"}
                                           for t in reversed(trail)]), hide_index=True,
                             column_config={"Reason": st.column_config.TextColumn(width="large")})
        locked = bool(appr) and store.has_outcome(opp)
        if locked:
            st.info("An outcome is recorded for this lead, so the decision is locked.", icon=":material/lock:")
        reworded = bool(appr) and status == "APPROVED" and bool(appr.get("payload_sha")) \
            and store.approval_covers(opp, draft_text or "") is False
        if locked:
            label = "Reason (decision locked)"
        elif appr:
            st.markdown("**Change decision**")
            st.caption(f"This lead is already **{status.lower()}**. To change it, give a reason of at least "
                       f"{MIN_REASON} characters. Every change is kept in the decision history.")
            label = f"Reason for the change (at least {MIN_REASON} characters)"
        else:
            label = f"Reason (required to reject, at least {MIN_REASON} characters; optional to approve)"
        reason = st.text_input(label, key=f"reason-{opp}", disabled=locked)
        b1, b2, _ = st.columns([1.3, 1, 3.7])
        same_approve = status == "APPROVED" and not reworded
        if b1.button("Approve again (new wording)" if reworded else "Approve", type="primary", key=f"ok-{opp}",
                     icon=":material/check:", disabled=bool(blocking) or locked or same_approve,
                     help="Already approved" if same_approve and not locked else None):
            # A friendlier message than the store's. The store makes the same check again and is
            # the one that actually decides; this only saves a round trip.
            if blocking:
                st.error("The draft guard still rejects this wording.")
            elif needs_am and not actor.is_account_manager:
                st.error("Only the account manager can approve this lead (BR03).")
            else:
                try:  # the store re-checks BR03 and that the lead is still open
                    # The approval is bound to the exact wording on screen, so it stays checkable
                    # afterwards whether what was sent is what was reviewed.
                    store.approve(opp, actor.user_id, actor.role, "APPROVED", reason, d.offer_id,
                                  channel=actor.channel, authenticated=actor.authenticated,
                                  payload=draft_text)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        if b2.button("Reject", key=f"no-{opp}", icon=":material/close:", disabled=locked or status == "REJECTED",
                     help="Already rejected" if status == "REJECTED" and not locked else None):
            try:
                store.approve(opp, actor.user_id, actor.role, "REJECTED", reason, d.offer_id,
                              channel=actor.channel, authenticated=actor.authenticated)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        if status == "APPROVED":
            st.markdown("**Record outcome** (after follow-up)")
            o1, o2, o3 = st.columns([2, 2, 1])
            disp = o1.selectbox("Outcome", ["WON", "LOST", "DEFERRED"], key=f"disp-{opp}")
            value = o2.number_input(f"Value ({cfg.money})", min_value=0.0, step=100.0, key=f"val-{opp}")
            o3.write("")
            if o3.button("Save outcome", key=f"out-{opp}"):
                try:
                    res = store.record_outcome(opp, disp, reason, value, actor.user_id,
                                               authenticated=actor.authenticated)
                    # Rerun so the decision box above redraws as locked; a toast survives the rerun.
                    st.toast(f"Outcome saved and linked to {', '.join(res['linked_signals'])}. "
                             "The decision is now locked.", icon=":material/lock:")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.caption("Outcome recording unlocks after approval.")
