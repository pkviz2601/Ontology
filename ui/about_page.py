"""Page 1 - About Project: objective, solution, ontology, rules, scoring, AI guardrails, with diagrams and live numbers."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import agents_view, architecture_view, diagrams, human_loop_page, machines_view, data_view, process_view, rep_guide, rules_editor, schema_view, scoring_view

RULES = [
    ("BR01", "Machine gate", "Asset must be Operating and owned by the listed customer", "Suppress / review"),
    ("BR02", "Machine gate", "Route to the asset's assigned dealer; customer vs asset master mismatch stops for review", "Route / review"),
    ("BR03", "Machine gate", "Consent: Do Not Contact suppresses; Account Manager Only needs account-manager approval", "Suppress / approver"),
    ("BR04", "Correlation", "Combine events, inspections, repairs and quotes on the same machine + subsystem within 45 days into one candidate", "Consolidate"),
    ("BR05", "Suppression", "An In Progress repair on the same subsystem absorbs the evidence; no separate sales lead", "Attach to repair"),
    ("BR06", "Suppression", "Open quote followed up in the last 14 days is already being worked; older open quote can create a follow-up lead", "Being worked / lead"),
    ("BR07", "Suppression", "Budget-declined quote: reconsider after 30 days only with new material evidence", "Defer / lead"),
    ("BR08", "Evidence strength", "Critical active alert is immediate; otherwise need repeated Medium/High events in 30 days or corroboration", "Lead / no lead"),
    ("BR09", "Maintenance", "Preventive maintenance when due date passed or hours reached, unless already scheduled or customer asked to wait", "Lead / defer"),
    ("BR10", "Contract", "New contract only if age <= 7 yrs, hours <= 8,000, Operating, customer-owned, no equivalent active contract", "Eligible / not"),
    ("BR11", "Contract", "A new contract does not cover a known condition; known open conditions must be resolved first", "Block / pass"),
    ("BR12", "Contract", "Active contract ending within 60 days is a renewal candidate; expired only if BR10 holds", "Lead"),
    ("BR13", "Routing", "Condition inside active base warranty goes to warranty/service review, not a sales lead", "Warranty review"),
    ("BR14", "Human review", "When ownership, consent, identity or subsystem match is uncertain, create a review task instead of outreach", "Review task"),
    ("BR15", "Explanation", "Every lead cites source record IDs and dates, why they belong together, suppressions checked, and required approvals", "Explain"),
]


def render(ctx: dict) -> None:
    r, cfg = ctx["r"], ctx["r"].cfg
    machines = r.machine_table()
    outcomes = machines["outcome"].value_counts().to_dict()
    leads = r.lead_table()
    stats = r.ontology.stats()
    reviews = outcomes.get("REVIEW", 0) + outcomes.get("WARRANTY_REVIEW", 0)
    not_pursued = len(machines) - outcomes.get("LEAD", 0) - reviews

    st.title("About Project")
    st.caption("Capstone 1 · Aftersales Lead Management using Ontology and Agentic AI · all data is fictional training data")

    k = st.columns(5)
    k[0].metric("Machines evaluated", len(machines))
    k[1].metric("Leads created", len(leads))
    k[2].metric("Dealers with leads", leads["dealer"].nunique() if len(leads) else 0)
    k[3].metric("Human review tasks", reviews)
    k[4].metric("Correctly not pursued", not_pursued)
    st.caption(f"Live figures for as-of date {cfg.as_of:%d %b %Y}. Every number comes from the engine run, not from typed text.")

    # Story order: why -> what -> who -> inputs -> model -> design -> logic -> AI -> people -> proof
    t_obj, t_sol, t_rep, t_data, t_ont, t_schema, t_rules, t_score, t_arch, t_agents, t_ai, t_hitl, t_proc, t_test = st.tabs(
        ["Objective", "Solution", "Roles and workflows", "Data", "Ontology", "Data schema", "Business rules", "Scoring",
         "Architecture", "Agents", "AI and guardrails", "Human in the Loop", "Process and ROI", "Testing and assumptions"])

    # ------------------------------------------------------------------ objective
    with t_obj:
        st.subheader("Objective")
        st.markdown(
            "Dealers receive aftersales signals from many systems: telematics alerts, repair orders, inspections, "
            "quotes, contracts, customer conversations. **No single row is a lead.** A meaningful lead appears only when "
            "evidence about the same machine is connected, checked against business rules, and explained.\n\n"
            "**Goal:** turn raw extracts into a ranked, explained, dealer-routed list of follow-ups that a person "
            "approves before any customer is contacted.")
        st.graphviz_chart(diagrams.problem_to_solution())
        a, b = st.columns(2)
        with a:
            st.markdown("**Problems it removes**")
            st.markdown("- Duplicate follow-ups for the same fault\n- Chasing a customer already being served (open repair, live quote)\n"
                        "- Contacting Do Not Contact or non-owning customers\n- Selling a contract for a known fault, or a "
                        "sales lead for something warranty covers\n- Leads nobody can explain")
        with b:
            st.markdown("**What the dealer gets**")
            st.markdown("- One ranked list per dealer, urgent leads first\n- Evidence with record IDs and dates for each lead\n"
                        "- Suppressions already checked and shown\n- Recommended offer and who must approve\n"
                        "- A review task, not outreach, whenever the data is uncertain")

    # ------------------------------------------------------------------ solution
    with t_sol:
        st.subheader("Solution at a glance")
        st.markdown(
            "**Design principle:** the LLM never decides eligibility, consent, suppression, scoring or routing. "
            "Those are plain, testable Python rules. GPT-4o only helps with wording and Q&A, behind guards. "
            "The full layered design, module map and technology are in the **Architecture** tab.")
        st.graphviz_chart(diagrams.architecture())
        st.subheader("How one machine becomes a decision")
        st.graphviz_chart(diagrams.decision_flow())
        st.subheader("Outcomes across all machines (live)")
        st.altair_chart(machines_view.outcome_chart(machines["outcome"]))

    with t_rep:
        rep_guide.render(ctx)

    with t_data:
        data_view.render(ctx)

    with t_arch:
        architecture_view.render(ctx)

    with t_agents:
        agents_view.render(ctx)

    with t_schema:
        schema_view.render(ctx)

    # ------------------------------------------------------------------ ontology
    with t_ont:
        st.subheader("Ontology: a machine-centred graph")
        st.markdown(
            "Each source sheet becomes a typed node. Named relationships connect them to the **Machine**, so asking "
            "*\"what do we know about AST013?\"* is a graph traversal, not a set of table joins. Agents and the copilot "
            "never read spreadsheets directly; they ask the ontology for a `MachineContext`.")
        st.graphviz_chart(diagrams.ontology())
        c1, c2 = st.columns([2, 3])
        with c1:
            st.markdown("**Live graph size**")
            st.metric("Nodes", stats["nodes"])
            st.metric("Edges", stats["edges"])
        with c2:
            types = {k: v for k, v in stats.items() if k not in ("nodes", "edges")}
            st.markdown("**Nodes by class**")
            st.bar_chart(pd.Series(types, name="nodes"))
        st.markdown(
            "**Why an ontology helps here**\n"
            "- Rules read like the business: *machine -> covered by -> warranty*, *customer -> has -> consent*.\n"
            "- Correlation by asset, subsystem and date is natural: every evidence node hangs off one machine.\n"
            "- Every conclusion can cite node IDs (AST, TEV, RO, INS, Q, EN, ...), which is what BR15 requires.\n"
            "- New sources (for example parts or CRM) are new node types, not a rewrite.")

    # ------------------------------------------------------------------ rules
    with t_rules:
        st.subheader("Business rules (editable)")
        st.caption("Source: the Business Rules sheet of the case workbook. Each built-in rule is a deterministic, unit-tested function.")
        rules_editor.render(ctx, RULES)
        st.markdown("**Outcome priority when a machine has several clusters** (first match wins):")
        st.code("REVIEW > WARRANTY_REVIEW > LEAD > ATTACH_TO_REPAIR > BEING_WORKED > WON > DEFERRED > SUPPRESSED > NO_LEAD",
                language=None)

    # ------------------------------------------------------------------ scoring
    with t_score:
        scoring_view.render(ctx)

    # ------------------------------------------------------------------ AI
    with t_ai:
        st.subheader("Where AI is used, and where it is not")
        st.table(pd.DataFrame([
            ("Rewrite the BR15 explanation in plain English", "Rejected if any record ID is dropped; original shown instead"),
            ("Draft a customer message", "Draft only, never sent; permitted channel only; blocked for Do Not Contact; no prices or internal IDs"),
            ("Review an explanation (LLM-as-a-judge)", "Deterministic citation checks always run next to the AI review"),
            ("Ask the copilot", "Read-only tools; dealer scope enforced inside the tools; cannot approve or contact"),
            ("Rules, scoring, routing, consent, approvals", "Never AI. Deterministic code only"),
        ], columns=["AI feature", "Guard"]))
        st.info("Agentic here means: a LangGraph workflow plus MCP tools that call the same rules engine, with a "
                "mandatory human interrupt. It does not mean the model is free to act.")
        st.markdown("**AI status:** " + ctx["llm"].status)

    with t_hitl:
        human_loop_page.render(ctx)

    with t_proc:
        process_view.render(ctx)

    # ------------------------------------------------------------------ testing
    with t_test:
        st.subheader("Testing")
        st.markdown(
            "- `tests/expected_outcomes.csv` holds the expected outcome for **all 40 machines**.\n"
            "- Rule tests for BR01-BR15, score checks, data-quality logging, workflow pause/resume, tool guards.\n"
            "- GPT-4o layer tested with a fake client, so tests need no network.\n"
            "- Run `python -m pytest -q` (255 tests); the **Evaluation and Cost** page shows the results live.")
        st.subheader("Stated assumptions")
        st.markdown(
            f"- As-of date is **{cfg.as_of:%d %b %Y}** (configurable).\n"
            "- BR04 uses a rolling 45-day window; older quotes on the same subsystem link to newer evidence.\n"
            "- IDs with an H prefix (ROH, INH, TEH) are routine history: used for BR09, not new evidence.\n"
            "- Standalone maintenance leads only when hours are reached or an inspection confirms; date-only overdue becomes a secondary offer.\n"
            "- Warranty-covered wear items (Brakes, Tires) go to review unless already quoted as customer-pay.\n"
            "- Expired contracts are re-offered only if they expired within 60 days, BR10 passes and BR11 finds no open condition.\n"
            "- Scoring weights and band thresholds are proposals to be tuned with the business.")
