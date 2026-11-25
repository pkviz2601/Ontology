"""Architecture tab, second half: technology stack, processing steps, LangGraph, MCP and where LangChain fits."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import stack_content as sc


@st.cache_data(show_spinner=False)
def _graph(_r, token: str):
    s = sc.langgraph_structure(_r)
    return s, sc.langgraph_dot(s)


def render(ctx: dict) -> None:
    r = ctx["r"]

    st.markdown("#### Technology stack")
    st.caption("Versions are read from the installed packages.")
    st.dataframe(pd.DataFrame(sc.stack_rows()), hide_index=True,
                 column_config={"What it does here": st.column_config.TextColumn(width="large"), "Where": st.column_config.TextColumn(width="medium")})
    st.info(sc.LANGCHAIN_NOTE)

    st.markdown("#### The process, step by step")
    st.dataframe(pd.DataFrame(sc.PROCESS, columns=["Step", "What happens", "Framework", "Code", "Input", "Output"]), hide_index=True,
                 column_config={"Output": st.column_config.TextColumn(width="large"), "Framework": st.column_config.TextColumn(width="medium")})
    st.markdown("**Four ways to run the same logic**")
    st.dataframe(pd.DataFrame(sc.RUN_MODES, columns=["Mode", "How", "What it does"]), hide_index=True,
                 column_config={"What it does": st.column_config.TextColumn(width="large")})

    st.markdown("#### LangGraph: the approval workflow")
    # Not id(r): a Python id is reused the moment an object is freed, and with injected alerts
    # a fresh run object is built on every rerun. Same key as every other cached view.
    struct, dot = _graph(r, f"{r.cfg.data_signature()}-{sorted(r.injected)}")
    st.graphviz_chart(dot)
    st.caption("Drawn from the real compiled graph: " + ", ".join(struct["nodes"]) + ". Dashed edges are conditional.")
    st.table(pd.DataFrame(sc.LANGGRAPH_FACTS, columns=["Topic", "Detail"]))
    with st.expander("State passed between nodes (LeadState)"):
        st.table(pd.DataFrame([{"Field": k, "Type": v} for k, v in struct["state"].items()]))
    with st.expander("How pause and resume look in code"):
        st.code("graph = build_graph(ontology, cfg, store)\n"
                "thread = {'configurable': {'thread_id': 'lead-AST001'}}\n"
                "out = graph.invoke({'asset_id': 'AST001'}, thread)      # runs until human_approval, then pauses\n"
                "pending = out['__interrupt__']                           # the leads waiting for a person\n"
                "final = graph.invoke(Command(resume=[{'opportunity_id': ..., 'decision': 'APPROVED', 'approver': 'Ravi'}]), thread)",
                language="python")

    st.markdown("#### MCP: the tool server")
    tools = sc.mcp_tools()
    st.table(pd.DataFrame(sc.MCP_FACTS, columns=["Topic", "Detail"]))
    t = st.columns(3)
    t[0].metric("Tools", len(tools))
    t[1].metric("Read-only", sum(x["Type"] == "Read" for x in tools))
    t[2].metric("Write", sum(x["Type"] == "Write" for x in tools))
    st.dataframe(pd.DataFrame(tools), hide_index=True,
                 column_config={"Parameters": st.column_config.TextColumn(width="large"), "What it does": st.column_config.TextColumn(width="large")})
    st.caption("Read from lead_engine/mcp_server.py. The dealer copilot uses a separate set of 5 read-only tools defined in lead_engine/copilot.py.")
