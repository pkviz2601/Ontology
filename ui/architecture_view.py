"""About Project > Architecture: layers, runtime flow, module map (line counts read from disk), decisions, ways to run."""
from __future__ import annotations


import pandas as pd
import streamlit as st

from lead_engine.config import PROJECT_ROOT

from . import diagrams, stack_view

# file -> (layer, responsibility)
MODULES = {
    "app.py": ("1 Presentation", "Streamlit entrypoint: page configuration and navigation, nothing else"),
    "ui/runtime.py": ("1 Presentation", "Shared state: the cached engine run, the store, the LLM, "
                                        "the acting identity, the sidebar and the live-data watch"),
    "ui/about_page.py": ("1 Presentation", "About Project page and its tabs"),
    "ui/lead_engine_page.py": ("1 Presentation", "Lead Engine page: queue, detail, copilot, machines, outcomes, data quality"),
    "ui/human_loop_page.py": ("1 Presentation", "Human in the Loop page: checkpoints and live queues"),
    "ui/lead_detail.py": ("1 Presentation", "Lead detail and approval layout"),
    "ui/machines_view.py": ("1 Presentation", "All machines: search, filter, drill-down"),
    "ui/dq_view.py": ("1 Presentation", "Data quality summary and findings"),
    "ui/copilot_view.py": ("1 Presentation", "Copilot chat, starter questions, follow-ups"),
    "ui/rules_editor.py": ("1 Presentation", "Editable business rules and parameters"),
    "ui/scoring_view.py": ("1 Presentation", "Scoring explanation and worked examples"),
    "ui/diagrams.py": ("1 Presentation", "Graphviz diagrams as strings"),
    "run_pipeline.py": ("2 Orchestration", "Command-line batch run and fast-lane injection"),
    "lead_engine/workflow.py": ("2 Orchestration", "LangGraph per-machine workflow with human-approval interrupt"),
    "lead_engine/mcp_server.py": ("2 Orchestration", "MCP tool server shared by workflow, UI and voice"),
    "lead_engine/voice_copilot.py": ("2 Orchestration", "Dealer voice copilot (text mode; STT/TTS pluggable)"),
    "lead_engine/engine.py": ("3 Domain engine", "Pipeline: evaluate every machine, fast lane, outcome priority"),
    "lead_engine/ingest.py": ("3 Domain engine", "Load workbook, type and normalise, data-quality log"),
    "lead_engine/ontology.py": ("3 Domain engine", "Machine-centred graph (networkx) and MachineContext"),
    "lead_engine/signals.py": ("3 Domain engine", "Evidence signals and 45-day correlation (BR04)"),
    "lead_engine/rules.py": ("3 Domain engine", "BR01-BR15 as deterministic functions"),
    "lead_engine/custom_rules.py": ("3 Domain engine", "Dashboard-defined rules BR16+ (can only add caution)"),
    "lead_engine/scoring.py": ("3 Domain engine", "0-100 score, five factors, bands"),
    "lead_engine/explain.py": ("3 Domain engine", "BR15 explanation citing record IDs"),
    "lead_engine/models.py": ("3 Domain engine", "Shared dataclasses: Signal, Cluster, Decision, RuleResult"),
    "lead_engine/config.py": ("3 Domain engine", "Load config.yaml plus dashboard overrides"),
    "lead_engine/evaluation.py": ("3 Domain engine", "Accuracy, score integrity, sensitivity, guard self-test, live GPT-4o evaluation, cost helpers"),
    "ui/agents_view.py": ("1 Presentation", "Agents tab: roster, permissions, deployment, live evidence"),
    "ui/agents_content.py": ("1 Presentation", "Facts about every agent-like component (shared with the HTML report)"),
    "ui/evaluation_page.py": ("1 Presentation", "Evaluation and Cost page"),
    "lead_engine/store.py": ("5 Data", "SQLite: decisions, approvals (with reasons), outcomes linked to signals, GPT-4o usage and evaluations"),
    "lead_engine/llm.py": ("4 AI services", "Azure OpenAI client, status and connection test"),
    "lead_engine/ai.py": ("4 AI services", "Rewrite, customer draft and judge with guards"),
    "lead_engine/copilot.py": ("4 AI services", "GPT-4o with read-only tool calling and dealer scope"),
}


def _lines(rel: str) -> int:
    p = PROJECT_ROOT / rel
    try:
        return len(p.read_text(encoding="utf-8").splitlines())
    except OSError:
        return 0


def render(ctx: dict) -> None:
    st.subheader("Architecture")
    st.markdown("A small, layered Python application. **Everything that decides runs as plain code**; the language "
                "model sits to the side and only helps with wording and Q&A. One engine feeds the dashboard, the "
                "LangGraph workflow, the MCP tools and the voice copilot, so they can never disagree.")

    st.markdown("#### Layers")
    st.graphviz_chart(diagrams.layered_architecture())

    st.markdown("#### What happens when a dealer uses the app")
    st.graphviz_chart(diagrams.request_flow())
    st.caption("Steps 2-4 run once per as-of date and are cached. Approving (6-7) writes to SQLite directly; "
               "the language model is never in that path.")

    stack_view.render(ctx)

    st.markdown("#### Module map")
    rows = [{"Layer": layer, "File": f, "Responsibility": what, "Lines": _lines(f)} for f, (layer, what) in MODULES.items()]
    df = pd.DataFrame(rows).sort_values(["Layer", "File"])
    layers = ["All"] + sorted(df["Layer"].unique())
    pick = st.radio("Show layer", layers, horizontal=True, key="arch-layer")
    view = df if pick == "All" else df[df["Layer"] == pick]
    st.dataframe(view, hide_index=True, column_config={"Responsibility": st.column_config.TextColumn(width="large"),
                                                       "Lines": st.column_config.NumberColumn(width="small")})
    st.caption(f"{len(df)} source files, {int(df['Lines'].sum()):,} lines (read from disk). 221 automated tests cover the engine, rules, scoring, workflow and AI guards.")

    st.markdown("#### Key design decisions")
    st.table(pd.DataFrame([
        ("Deterministic core", "Eligibility, consent, suppression, scoring and routing are code, not prompts",
         "Auditable, testable and repeatable; the model cannot override a rule"),
        ("Ontology as a graph", "Every record hangs off its machine through named relationships",
         "Rules read like the business; correlation and citation come naturally"),
        ("Human gate in the data layer", "`store.approve` accepts only open leads and needs a reason to reject",
         "No screen or tool can skip approval"),
        ("One engine, many front doors", "Dashboard, LangGraph, MCP tools and voice call the same functions",
         "Same answer everywhere"),
        ("Config over code", "Windows, thresholds, weights and custom rules live in YAML edited from the UI",
         "The business tunes behaviour without a release"),
        ("Local first", "SQLite and files; no server or cloud account besides Azure OpenAI",
         "Easy to run, demo and test; swap for Postgres later"),
        ("Guarded AI", "Record-ID guard on rewrites, no prices in drafts, read-only copilot tools with dealer scope",
         "AI helps without becoming a risk"),
    ], columns=["Decision", "How", "Why"]))

    st.markdown("#### Security and privacy")
    st.markdown("- Azure keys live in `.env` or Streamlit secrets, are git-ignored, and are never displayed.\n"
                "- The copilot is read-only and dealer-scoped inside its tools, not by prompt.\n"
                "- Do Not Contact customers are suppressed by BR03 before any lead exists; drafts are blocked for them.\n"
                "- Every approval, rejection and outcome is stored with who, role, time, reason and the source record IDs.\n"
                "- All data in this project is fictional.")

    st.markdown("#### Ways to run it")
    st.table(pd.DataFrame([
        ("Dashboard", "`streamlit run app.py`", "Pages, approvals, copilot"),
        ("Batch", "`python run_pipeline.py`", "Writes leads, decisions, DQ log and explanations to outputs/"),
        ("Fast lane", "`python run_pipeline.py --fast-lane AST013 --subsystem Hydraulics`", "Injects a Critical alert; pinned first"),
        ("Workflow", "`python -m lead_engine.workflow AST001`", "Pauses for approval, then resumes"),
        ("Tool server", "`python -m lead_engine.mcp_server`", "MCP over stdio"),
        ("Tests", "`python -m pytest -q`", "221 tests, no network needed"),
    ], columns=["Mode", "Command", "What it does"]))

    st.markdown("#### Scaling path")
    st.markdown("Prototype to production keeps the same engine: replace Excel with the real source systems in `ingest.py`, "
                "SQLite with Postgres in `store.py`, the in-memory LangGraph checkpointer with a persistent one, add sign-in so "
                "approver identity and role come from the identity provider, and add notifications and SLAs around the approval queue.")
