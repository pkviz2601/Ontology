"""Help popover for each AI feature: what it does in plain words, which agent is involved, and live usage."""
from __future__ import annotations

import streamlit as st

from lead_engine import evaluation as ev

from .agents_content import AGENTS, KIND

FEATURES = {
    "judge": {"agent": "A11", "title": "Review explanation (LLM-as-a-judge)",
              "what": "A proofreader for the lead explanation. It checks that nothing is missing and nothing is made up, before a person approves the lead.",
              "how": ["**Checklist (plain code, always runs):** are all record IDs, dates, the grouping reason, the rules checked and the approver in the text?",
                      "**GPT-4o review:** reads the explanation next to the original records and rule results, and flags any statement they do not support.",
                      "**Result:** a PASS or FAIL banner, a clarity score out of 5 and a list of any unsupported claims."],
              "note": "It never changes a score, rule or routing. On the engine's own text it nearly always passes; it matters most for AI-written text (the GPT-4o rewrite and customer drafts)."},
    "draft": {"agent": "A10", "title": "Draft customer message (GPT-4o)",
              "what": "Writes a short, polite message the dealer can edit and send. It is a draft only and nothing is sent automatically.",
              "how": ["Uses only the facts of this lead: the issue, the recommended next step and the customer's permitted contact channel.",
                      "A guard blocks prices, promises, internal scores and record IDs. It is blocked for Do Not Contact customers.",
                      "If GPT-4o's text fails the guard, a safe template is shown instead."],
              "note": "The dealer always reviews and sends it themselves."},
    "rewrite": {"agent": "A9", "title": "GPT-4o rewrite of the explanation",
                "what": "Rewrites the rule-based explanation in plain English for a dealer. It is optional.",
                "how": ["GPT-4o is given only the explanation text and told not to add facts, numbers or promises.",
                        "Guard: if the rewrite drops any record or rule ID, it gets one retry that names the missing IDs.",
                        "If it still fails, the original rule-based text is shown and the page says so."],
                "note": "Scores and decisions are untouched. Only the wording changes."},
    "copilot": {"agent": "A12", "title": "Dealer Copilot",
                "what": "A chat assistant that answers questions about leads and machines using only the engine's data.",
                "how": ["It decides which read-only tools to call (ranked leads, a lead's explanation, a machine's decision, machine evidence, portfolio summary).",
                        "It can call several tools in a row (up to 6 rounds) before answering, and cites record IDs.",
                        "The Agent trace above each answer shows every tool it used, with timing."],
                "note": "It is the only true agent here, because it picks its own next step. It cannot approve, reject or contact anyone."},
}


def _usage(store, cfg, feature: str) -> dict:
    df = ev.usage_frame(store)
    if df.empty:
        return {}
    df = df[df["feature"] == feature]
    if df.empty:
        return {}
    pricing = {"input_per_million_tokens": 2.5, "output_per_million_tokens": 10.0, **(cfg.llm.get("pricing") or {})}
    tin, tout = int(df["prompt_tokens"].sum()), int(df["completion_tokens"].sum())
    return {"calls": len(df), "failed": int((df["ok"] == 0).sum()), "tin": tin, "tout": tout,
            "ms": df["latency_ms"].mean(), "cost": ev.cost(tin, tout, pricing)}


def agent_help(feature: str, store, cfg) -> None:
    f = FEATURES[feature]
    a = next(x for x in AGENTS if x["id"] == f["agent"])
    with st.popover("", icon=":material/help:", help="What is this? Which agent runs it? How much has it been used?"):
        st.markdown(f"#### {f['title']}")
        st.markdown(f["what"])
        st.markdown("**How it works**")
        for line in f["how"]:
            st.markdown(f"- {line}")
        st.caption(f["note"])
        st.divider()
        st.markdown(f"**Agent involved:** {a['id']} {a['name']} · {KIND[a['kind']]}")
        st.markdown(f"- **Model:** {a['model']}\n- **Autonomy:** {a['autonomy']}\n- **Input:** {a['inputs']}\n- **Output:** {a['outputs']}\n"
                    f"- **Tools:** {a['tools']}\n- **Guardrails:** {a['guardrails']}\n- **Human role:** {a['human']}")
        st.divider()
        u = _usage(store, cfg, feature)
        st.markdown("**Usage so far (all sessions)**")
        if not u:
            st.caption("Not used yet. Click the button and this fills in.")
        else:
            c = st.columns(3)
            c[0].metric("Calls", u["calls"], f"{u['failed']} failed" if u["failed"] else "none failed", delta_color="off")
            c[1].metric("Tokens in / out", f"{u['tin']:,} / {u['tout']:,}")
            c[2].metric("Avg time", f"{u['ms'] / 1000:.1f}s")
            st.caption(f"Estimated cost so far: ${u['cost']:.4f} (at the configured GPT-4o rates). Full breakdown is on the Evaluation and Cost page.")
