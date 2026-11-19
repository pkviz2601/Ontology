"""Ask the copilot tab: starter questions built from live data, tool-use transparency, and follow-up suggestions."""
from __future__ import annotations

import re

import streamlit as st

from lead_engine.copilot import ask

from . import agent_trace
from .help_popover import agent_help

TOOL_LABEL = {"list_leads": "ranked leads", "get_lead": "lead explanation", "machine_decision": "machine decision and rules",
              "machine_context": "machine evidence", "portfolio_summary": "portfolio summary"}


def _scoped(r, dealer_id):
    leads = [d for d in r.leads if not dealer_id or d.dealer_id == dealer_id]
    results = {a: m for a, m in r.results.items() if not dealer_id or m.decisions[0].dealer_id == dealer_id}
    return leads, results


def _starters(r, dealer_id) -> dict[str, list[str]]:
    leads, results = _scoped(r, dealer_id)
    first = lambda outcome: next((a for a, m in results.items() if m.outcome == outcome), None)  # noqa: E731
    top = leads[0] if leads else None
    am = next((d for d in leads if "Account manager" in d.approvals_required), None)
    supp, warr, rev = first("SUPPRESSED"), first("WARRANTY_REVIEW"), first("REVIEW")

    prioritise = ["Which leads should I call first today, and why?",
                  "Show my top 5 leads with their offer and score.",
                  "Summarise all machine outcomes: how many leads, reviews and suppressions?"]
    explain, why_not, facts = [], [], []
    if top:
        explain += [f"Explain the lead for {top.asset_id}: what evidence supports it?",
                    f"Why did {top.asset_id} score {top.score}? Break the score down."]
        facts += [f"What are the consent and warranty status of {top.asset_id}?",
                  f"List the telematics events, repair orders and quotes for {top.asset_id}."]
    if am:
        explain.append(f"Who has to approve the lead for {am.asset_id}, and why?")
    if supp:
        why_not.append(f"Why is {supp} not being pursued?")
    if warr:
        why_not.append(f"Why does {warr} go to warranty review instead of becoming a lead?")
    if rev:
        why_not.append(f"Why does {rev} need a human review, and what should the reviewer check?")
    return {"Prioritise my day": prioritise, "Understand a lead": explain,
            "Why is it not a lead?": why_not, "Machine facts": facts}


def _ask_cb(q: str) -> None:
    st.session_state["cp-pending"] = q


def render(ctx: dict) -> None:
    r, llm, dealer_id, dealer_choice = ctx["r"], ctx["llm"], ctx["dealer_id"], ctx["dealer_choice"]
    hist_key = f"chat-{dealer_choice}"
    st.session_state.setdefault(hist_key, [])
    hist = st.session_state[hist_key]

    # ------------------------------------------------------------ top bar
    t1, t2, t3, t4 = st.columns([8, 3, 2, 1])
    t1.caption(f"Scope: **{dealer_choice}** · answers come only from the engine's data (read-only tools) and cite record IDs.")
    t2.badge("AI connected" if llm.configured else "AI not configured", color="green" if llm.configured else "orange")
    with t4:
        agent_help("copilot", ctx["store"], r.cfg)
    if t3.button("Clear chat", disabled=not hist, key="cp-clear"):
        st.session_state[hist_key] = []
        st.rerun()
    if not llm.configured:
        st.warning(f"{llm.status}. Add your keys to `.env` and restart to enable answers.")

    # ------------------------------------------------------------ welcome + starters
    if not hist:
        with st.container(border=True):
            st.markdown("#### What would you like to know?")
            st.markdown("Pick a starter question or type your own below. Questions are built from today's real leads and machines.")
            groups = {k: v for k, v in _starters(r, dealer_id).items() if v}
            cols = st.columns(len(groups) or 1)
            for col, (title, qs) in zip(cols, groups.items()):
                with col:
                    st.markdown(f"**{title}**")
                    for i, q in enumerate(qs):
                        st.button(q, key=f"cp-s-{title}-{i}", on_click=_ask_cb, args=(q,), width="stretch")
        with st.expander("What the copilot can and cannot do"):
            c1, c2 = st.columns(2)
            c1.markdown("**Can**\n- Rank and explain leads, with score breakdown\n- Explain why a machine is *not* a lead (rules, evidence)\n"
                        "- Show a machine's owner, consent, warranty, events, repairs, inspections and quotes\n"
                        "- Summarise outcomes for your dealer scope")
            c2.markdown("**Cannot**\n- Approve, reject or contact anyone (use *Lead detail and approval*)\n"
                        "- See other dealers' customers when a dealer is selected\n- Answer from outside the data: it says so instead\n"
                        "- Suggest contacting a Do Not Contact customer")

    # ------------------------------------------------------------ history
    for i, m in enumerate(hist):
        with st.chat_message(m["role"]):
            if m["role"] == "assistant" and "tools" in m:
                agent_trace.show(agent_trace.copilot_steps(m), title="Agent trace", expanded=(i == len(hist) - 1))
            st.markdown(m["content"])

    # ------------------------------------------------------------ follow-ups for the last answer
    if hist and hist[-1]["role"] == "assistant":
        ids = list(dict.fromkeys(re.findall(r"\bAST\d{3}\b", hist[-1]["content"])))[:2]
        follow = [f"Show the full evidence and rules for {a}" for a in ids]
        follow += ["Which lead is the most urgent and why?"] if not ids else []
        if follow:
            st.caption("Suggested follow-ups")
            cols = st.columns(len(follow))
            for i, (col, q) in enumerate(zip(cols, follow)):
                col.button(q, key=f"cp-f-{len(hist)}-{i}", on_click=_ask_cb, args=(q,), width="stretch")

    typed = st.chat_input("Ask about leads, machines, rules or evidence...")
    q = st.session_state.pop("cp-pending", None) or typed
    if q:
        with st.chat_message("user"):
            st.markdown(q)
        with st.chat_message("assistant"):
            with st.spinner("Looking it up..."):
                try:
                    res = ask(q, [{"role": m["role"], "content": m["content"]} for m in hist[-8:]], r, llm, dealer_id)
                except Exception as exc:
                    res = {"answer": f"AI call failed: {type(exc).__name__}: {str(exc)[:200]}", "tool_calls": []}
        hist += [{"role": "user", "content": q}, {"role": "assistant", "content": res["answer"], "tools": res["tool_calls"],
                  "rounds": res.get("rounds"), "total_ms": res.get("total_ms")}]
        st.rerun()
