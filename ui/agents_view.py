"""About Project > Agents: every agent-like component, its role and limits, how many exist, where they run, and live evidence."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from lead_engine import evaluation as ev

from . import agents_story as story, diagrams
from .agents_content import AGENTS, AREA_TO_AGENT, COLLAB, DEPLOYMENT, FEATURE_AGENT, KIND, PERMISSIONS, PERMISSIONS_COLS, counts

ICON = {"DET": "⚙️", "FLOW": "🔀", "SKILL": "✍️", "AGENT": "🤖", "TOOLS": "🧰"}


def live_usage(store, cfg) -> pd.DataFrame:
    pricing = {"currency": "USD", "input_per_million_tokens": 2.5, "output_per_million_tokens": 10.0, **(cfg.llm.get("pricing") or {})}
    use = ev.usage_frame(store)
    if use.empty:
        return pd.DataFrame()
    g = use.groupby("feature").agg(calls=("feature", "size"), failed=("ok", lambda s: int((s == 0).sum())), tin=("prompt_tokens", "sum"),
                                   tout=("completion_tokens", "sum"), ms=("latency_ms", "mean")).reset_index()
    g["Agent"] = g["feature"].map(lambda f: FEATURE_AGENT.get(f, f))
    g["Cost"] = [ev.cost(a, b, pricing) for a, b in zip(g["tin"], g["tout"])]
    return pd.DataFrame({"Agent": g["Agent"], "Calls": g["calls"], "Failed": g["failed"], "Input tokens": g["tin"], "Output tokens": g["tout"],
                         "Avg latency (s)": (g["ms"] / 1000).round(1), "Cost (USD)": g["Cost"].round(4)})


def safety_by_agent(r) -> pd.DataFrame:
    guards = pd.DataFrame(ev.guard_selftest(r))
    by = guards.groupby("area")["passed"].agg(["sum", "count"]).reset_index()
    return pd.DataFrame({"Safety area": by["area"], "Agent": by["area"].map(AREA_TO_AGENT),
                         "Checks passed": [f"{int(a)}/{int(b)}" for a, b in zip(by["sum"], by["count"])]})


def render(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    c = counts()
    st.subheader("Agents")
    st.markdown(f"DealerPulse is built from **{c['components']} cooperating components**: **{c['deterministic']} engine stages** (plain code), "
                f"**{c['workflows']} workflow**, **{c['llm_skills']} AI skills** (one GPT-4o call each), **{c['llm_agents']} AI agent**, and a tool server. "
                f"Only **{c['llm_powered']} use a language model**, and only **{c['llm_agents']} decides its own next step**. The rest are deterministic code, so the decisions "
                "that matter (eligibility, consent, suppression, scoring, routing, approval) never depend on a model's judgment.")
    st.caption("**What 'agent' means here:** software that chooses its own next step. Only the Dealer Copilot does. The engine stages are called stages, not agents: "
               "they are fixed code that gives the same output for the same input (deterministic), so no model is involved.")
    st.info("**Why this matters:** an AI agent is useful because it is flexible, and risky for the same reason. DealerPulse gives each job to the kind of "
            "component that suits it: exact code where a wrong answer has a cost, a language model where a wrong answer is cheap to catch, and a person where "
            "someone has to be accountable.", icon=":material/lightbulb:")

    st.markdown("#### The story: how the components take a machine to a decision")
    st.dataframe(pd.DataFrame(story.CHAPTERS, columns=["Chapter", "Components", "What happens", "Why it is built this way"]), hide_index=True, width="stretch",
                 column_config={x: st.column_config.TextColumn(width="large") for x in ("What happens", "Why it is built this way")})

    t = st.columns(5)
    t[0].metric("Components", c["components"], "stages, skills, 1 agent, tools", delta_color="off")
    t[1].metric("Use an LLM", c["llm_powered"], f"{c['llm_agents']} AI agent + {c['llm_skills']} AI skills", delta_color="off")
    t[2].metric("Engine stages", c["deterministic"], "fixed, tested code, no LLM", delta_color="off")
    t[3].metric("Tools exposed", c["copilot_tools"] + c["mcp_tools"], f"{c['copilot_tools']} copilot + {c['mcp_tools']} MCP", delta_color="off")
    t[4].metric("Can act alone", c["autonomous_write_actions"], "none contacts or approves", delta_color="off")

    st.markdown("#### How they work together")
    st.graphviz_chart(diagrams.agent_map())
    st.caption("Colours: blue engine stage · amber workflow · purple AI skill · green AI agent · grey tool server. "
               "Dashed lines are optional or on-request. The hexagon is the human gate.")

    st.markdown("#### Agent roster")
    pick = st.radio("Show", ["All"] + list(KIND.values()), horizontal=True, key="ag-kind")
    for a in AGENTS:
        if pick != "All" and KIND[a["kind"]] != pick:
            continue
        with st.expander(f"{ICON[a['kind']]} **{a['id']} · {a['name']}** · {KIND[a['kind']]} · {a['model']}", expanded=a["kind"] == "AGENT"):
            st.markdown(a["role"])
            left, right = st.columns(2)
            left.markdown(f"**Autonomy:** {a['autonomy']}\n\n**Inputs:** {a['inputs']}\n\n**Outputs:** {a['outputs']}")
            right.markdown(f"**Tools it can use:** {a['tools']}\n\n**Guardrails:** {a['guardrails']}\n\n**Human oversight:** {a['human']}")
            st.caption(f"Code: `{a['code']}`")

    st.markdown("#### What each one does, and what data it touches")
    st.dataframe(pd.DataFrame([{"Agent": f"{a['id']} {a['name']}", "Type": KIND[a["kind"]], "Actions": story.ACTIONS[a["id"]],
                                "Reads": story.DATA_PATH[a["id"]][0], "How it moves through the data": story.DATA_PATH[a["id"]][1],
                                "Produces": story.DATA_PATH[a["id"]][2]} for a in AGENTS]), hide_index=True, width="stretch",
                 column_config={x: st.column_config.TextColumn(width="large") for x in ("Reads", "How it moves through the data", "Produces")})
    st.caption("The first seven work on every machine in one pass. The skills (A9-A11, A14) each look at one lead only. "
               "Only the Dealer Copilot (A12) searches for itself, and only through read-only tools.")

    st.markdown("#### Rules engine or agent: what is the same, what is different")
    st.markdown("The Rules Engine (A4) and the Dealer Copilot (A12) sit at opposite ends. Comparing them shows why they are kept apart.")
    st.dataframe(pd.DataFrame(story.COMPARE, columns=["", "Rules Engine (A4)", "AI agent (Dealer Copilot, A12)"]), hide_index=True, width="stretch",
                 column_config={x: st.column_config.TextColumn(width="large") for x in ("Rules Engine (A4)", "AI agent (Dealer Copilot, A12)")})
    st.markdown("**What they share**")
    st.markdown("\n".join(f"- {x}" for x in story.SHARED))

    st.markdown("#### What each agent is allowed to do")
    rows = [{"Agent": f"{a['id']} {a['name']}", **dict(zip(PERMISSIONS_COLS, PERMISSIONS[a["id"]]))} for a in AGENTS]
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.info("No agent can contact a customer, and none can approve a lead on its own. Approval always comes from a person, enforced in the data layer, "
            "so a different screen or tool cannot skip it.")

    st.markdown("#### How many are deployed, and where")
    st.dataframe(pd.DataFrame(DEPLOYMENT, columns=["Components", "Where they run", "How they start", "Instances"]), hide_index=True,
                 column_config={"Where they run": st.column_config.TextColumn(width="large"), "How they start": st.column_config.TextColumn(width="large")})
    st.caption("This is a single-machine prototype: nothing is deployed as a separate service. The dashboard process hosts the pipeline and the LLM features; "
               "the workflow and tool server run on demand. For production each could become its own service behind the same interfaces.")

    st.markdown("#### One request, step by step")
    st.dataframe(pd.DataFrame(COLLAB, columns=["Step", "Who", "What happens"]), hide_index=True,
                 column_config={"What happens": st.column_config.TextColumn(width="large")})

    st.markdown("#### Evidence from the running system")
    usage = live_usage(store, r.cfg)
    if usage.empty:
        st.info("No GPT-4o calls recorded yet. Use a rewrite, draft, review or copilot question, or run the live evaluation, and per-agent usage appears here.")
    else:
        st.dataframe(usage, hide_index=True)
    st.dataframe(safety_by_agent(r), hide_index=True)
    st.caption("The safety checks push known-bad outputs and unsafe actions at the real guards. Details are on the Evaluation and Cost page.")

    st.markdown("#### Why this design is the point")
    st.markdown("\n".join(f"- {x}" for x in story.IMPORTANCE))
