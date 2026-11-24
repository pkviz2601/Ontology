"""Agent Trace: which agent did what, in order, shown before the details on a page.

Lead trace: rebuilt from the engine's real outputs for one lead (no extra computation, nothing invented).
Copilot trace: the actual tool calls GPT-4o made for one answer, with timing.
"""
from __future__ import annotations

import html

import streamlit as st

KIND_ICON = {"DET": "⚙️", "FLOW": "🔀", "SKILL": "✍️", "AGENT": "🤖", "TOOLS": "🧰", "HUMAN": "🧑"}
KIND_LABEL = {"DET": "Deterministic", "FLOW": "Workflow", "SKILL": "LLM skill", "AGENT": "LLM agent", "TOOLS": "Tool", "HUMAN": "Human"}

TOOL_AGENT = {"list_leads": "Lead Ranker", "get_lead": "Lead Explainer", "machine_decision": "Decision Lookup",
              "machine_context": "Evidence Lookup", "portfolio_summary": "Portfolio Summary"}


def _row(step: dict) -> str:
    # This row is rendered with unsafe_allow_html, and `meta` and `action` carry workbook text and
    # model output. Escaping them keeps a technician's note from becoming markup on the page.
    status = step.get("status", "done")
    mark = {"done": "✅", "pending": "⏳", "skipped": "➖", "warn": "🟠", "fail": "❌"}.get(status, "✅")
    meta = f" · {html.escape(str(step['meta']))}" if step.get("meta") else ""
    return (f"{mark} {KIND_ICON.get(step['kind'], '•')} **{html.escape(str(step['agent']))}** "
            f"<span style='opacity:.65'>({KIND_LABEL.get(step['kind'], '')}{meta})</span>  \n"
            f"&nbsp;&nbsp;&nbsp;&nbsp;↳ {html.escape(str(step['action']))}")


def show(steps: list[dict], title: str = "Agent trace", expanded: bool = True, caption: str | None = None) -> None:
    done = sum(1 for s in steps if s.get("status", "done") in ("done", "warn"))
    with st.expander(f":material/account_tree: {title} · {done} of {len(steps)} steps", expanded=expanded):
        if caption:
            st.caption(caption)
        for s in steps:
            st.markdown(_row(s), unsafe_allow_html=True)


# ------------------------------------------------------------------ lead detail
def lead_steps(r, d, lc, evidence, status: str, appr: dict | None, ss) -> list[dict]:
    """ss = st.session_state, used to show which on-demand GPT-4o steps were run for this lead."""
    opp = d.opportunity_id
    dq = [x for x in r.ds.dq_log if x["record_id"] in (d.asset_id, d.customer_id, d.dealer_id)]
    kinds = sorted({s.kind for s in evidence})
    rr = d.rule_results
    flagged = [x for x in rr if x.result not in ("PASS", "INFO")]
    steps = [
        {"agent": "A1 Data Steward", "kind": "DET", "action":
            f"Loaded and cleaned the workbook; {len(dq)} data-quality finding(s) touch this machine/customer" +
            (": " + "; ".join(x["issue"] for x in dq[:2]) if dq else "."),
         "status": "warn" if dq else "done"},
        {"agent": "A2 Ontology Builder", "kind": "DET", "action":
            f"Linked {d.asset_id} → owner {d.customer_id} → dealer {d.dealer_id}, with consent, warranty and "
            f"{len(lc.telematics)} telematics, {len(lc.repair_orders)} repair, {len(lc.inspections)} inspection and {len(lc.quotes)} quote records."},
        {"agent": "A3 Signal Correlator", "kind": "DET", "action":
            f"Combined {len(d.signal_ids)} signal(s) ({', '.join(kinds) or 'none'}) on {d.subsystem} into one cluster (BR04, 45-day window)."},
        {"agent": "A4 Rules Engine", "kind": "DET", "action":
            f"Checked {len(rr)} rule result(s) ({', '.join(sorted({x.rule_id for x in rr}))}): " +
            (f"{len(flagged)} need attention ({', '.join(x.rule_id for x in flagged)})." if flagged else "all gates passed.") +
            f" Outcome: {d.outcome}.", "status": "warn" if flagged else "done"},
        {"agent": "A5 Scoring Agent", "kind": "DET", "action":
            f"Scored {d.score}/100 ({d.band}); offer {d.offer_id}; approval by {' + '.join(d.approvals_required)}" +
            ("; flagged URGENT." if d.urgent else ".")},
        {"agent": "A6 Explainer", "kind": "DET", "action": f"Wrote the BR15 explanation citing {len(d.signal_ids)} source record(s)."},
    ]
    for key, agent, label in (("rw", "A9 Explanation Rewriter", "Rewrote the explanation in plain English"),
                              ("dr", "A10 Customer Draft Writer", "Drafted a customer message (never sent)"),
                              ("jg", "A11 Explanation Judge", "Reviewed the explanation against the facts")):
        ran = f"{key}-{opp}" in ss
        steps.append({"agent": agent, "kind": "SKILL", "status": "done" if ran else "skipped",
                      "action": label + " with GPT-4o." if ran else "Not run. Optional: use the Explanation or AI assistance tab."})
    if appr:
        steps.append({"agent": f"{appr['approver']} ({appr['approver_role']})", "kind": "HUMAN",
                      "action": f"{status.title()} on {appr['decided_at'][:16].replace('T', ' ')}" +
                                (f". Reason: {appr['reason']}" if appr["reason"] else "."), "meta": "A7 Approval Ledger recorded it"})
    else:
        steps.append({"agent": "Human approval gate", "kind": "HUMAN", "status": "pending",
                      "action": "Waiting for " + " + ".join(d.approvals_required) + ". No customer is contacted until then."})
    return steps


# ------------------------------------------------------------------ copilot
def copilot_steps(res: dict) -> list[dict]:
    tools = res.get("tools") or []
    steps = [{"agent": "A12 Dealer Copilot", "kind": "AGENT",
              "action": "Read the question and chose which read-only tools to call." if tools else "Answered directly without calling any tool.",
              "meta": "GPT-4o"}]
    for t in tools:
        args = ", ".join(f"{k}={v!r}" for k, v in t["args"].items())
        extra = f" · {t['ms']} ms · {t['chars']:,} chars returned" if "ms" in t else ""
        steps.append({"agent": f"{TOOL_AGENT.get(t['tool'], t['tool'])} · {t['tool']}({args})", "kind": "TOOLS",
                      "action": ("Returned data from the engine" if t.get("ok", True) else "Refused or failed (out of scope or unknown)") + extra,
                      "status": "done" if t.get("ok", True) else "fail"})
    rounds = res.get("rounds")
    total = res.get("total_ms")
    steps.append({"agent": "A12 Dealer Copilot", "kind": "AGENT",
                  "action": "Wrote the answer from the tool results only, citing record IDs." +
                            (f" {rounds} model round(s), {total / 1000:.1f}s total." if rounds and total else ""),
                  "meta": "GPT-4o"})
    return steps
