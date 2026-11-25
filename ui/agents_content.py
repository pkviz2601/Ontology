"""Facts about every agent-like component, shared by the app tab and the HTML report (no Streamlit imports).

Everything here describes what the code actually does today. Counts that can be read from the code are read from it.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# kind: DET = deterministic pipeline agent, FLOW = orchestrated workflow, SKILL = single-call LLM skill,
#       AGENT = LLM agent with a tool loop, TOOLS = tool server, DIALOG = scripted dialogue (no LLM)
KIND = {"DET": "Deterministic agent", "FLOW": "Workflow orchestrator", "SKILL": "LLM skill", "AGENT": "LLM agent",
        "TOOLS": "Tool server", "DIALOG": "Scripted dialogue"}
KIND_COLOR = {"DET": "#d6e6fa", "FLOW": "#fde9bf", "SKILL": "#e9dcf7", "AGENT": "#d8f0dd", "TOOLS": "#e6e9ed", "DIALOG": "#e6e9ed"}

AGENTS: list[dict] = [
    {"id": "A1", "name": "Data Steward", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Loads the Excel extracts, types and normalises every column, and logs data-quality findings. Raw sheets are never edited.",
     "inputs": "Case workbook (12 data sheets, Business Rules and Offers among them)", "outputs": "Clean tables and a data-quality log",
     "tools": "Read workbook", "guardrails": "Raw data is read-only; every fix is a logged finding, not a silent change",
     "human": "Data owner resolves the findings", "code": "lead_engine/ingest.py"},
    {"id": "A2", "name": "Ontology Builder", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Builds the machine-centred graph so every record hangs off its machine through named relationships (OWNS, COVERED_BY, RAISED...).",
     "inputs": "Clean tables", "outputs": "Typed graph and a MachineContext per machine",
     "tools": "Graph queries", "guardrails": "Other components ask the graph; they never read spreadsheets directly",
     "human": "None needed", "code": "lead_engine/ontology.py"},
    {"id": "A3", "name": "Signal Correlator", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Turns records into evidence signals and combines related ones on the same machine and subsystem within a rolling 45-day window (BR04).",
     "inputs": "MachineContext", "outputs": "Evidence clusters that keep every source record ID",
     "tools": "None", "guardrails": "Source record IDs are carried through so every lead can cite them (BR15)",
     "human": "None needed", "code": "lead_engine/signals.py"},
    {"id": "A4", "name": "Rules Engine", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Applies BR01-BR15 plus any custom rules (BR16+): eligibility, consent, routing, suppression, warranty, contracts. Creates review tasks when unsure (BR14).",
     "inputs": "Evidence clusters, consent, warranty, contracts", "outputs": "An outcome per machine: LEAD, REVIEW, SUPPRESSED, WARRANTY_REVIEW and more",
     "tools": "None", "guardrails": "Pure, tested functions; custom rules can only add caution; 40/40 machines match the benchmark",
     "human": "Review tasks go to a person", "code": "lead_engine/rules.py, custom_rules.py"},
    {"id": "A5", "name": "Scoring Agent", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Scores each lead 0-100 from severity, corroboration, value, urgency and recency, assigns the band, and chooses the offer.",
     "inputs": "Qualified clusters", "outputs": "Score, breakdown, band, offer, approvals required",
     "tools": "None", "guardrails": "Weights live in config; score is checked for range, sum, bands and determinism",
     "human": "Aftersales manager tunes weights", "code": "lead_engine/scoring.py"},
    {"id": "A6", "name": "Explainer", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Writes the BR15 explanation for every lead: records and dates used, why they belong together, rules checked, recommended action and approver.",
     "inputs": "Decision, cluster, context", "outputs": "Explanation text citing every record ID",
     "tools": "None", "guardrails": "A test checks each lead cites every source record",
     "human": "Approver reads it before deciding", "code": "lead_engine/explain.py"},
    {"id": "A7", "name": "Approval Ledger", "kind": "DET", "autonomy": "None: fixed code", "model": "None",
     "role": "Stores decisions, human approvals (who, role, reason, time) and outcomes linked to source signals, and enforces the approval gate in the data layer.",
     "inputs": "Decisions, approvals, outcomes, GPT-4o usage", "outputs": "Audit trail in SQLite",
     "tools": "Write to SQLite", "guardrails": "Accepts only open leads; rejection needs a reason; outcome only after approval",
     "human": "Every write comes from a person's action", "code": "lead_engine/store.py"},
    {"id": "A8", "name": "Lead Workflow (LangGraph)", "kind": "FLOW", "autonomy": "Runs a fixed graph; pauses for a person", "model": "None (optional text polish)",
     "role": "Runs one machine through load context, correlate, decide, then pauses at a human-approval interrupt before recording anything.",
     "inputs": "A machine ID", "outputs": "Decisions and, after resume, recorded approvals",
     "tools": "The same engine functions", "guardrails": "interrupt() stops the graph; nothing downstream runs until a person resumes it",
     "human": "Approver resumes with a decision", "code": "lead_engine/workflow.py"},
    {"id": "A9", "name": "Explanation Rewriter", "kind": "SKILL", "autonomy": "Single call, output validated", "model": "Azure OpenAI GPT-4o",
     "role": "Rewrites the BR15 explanation in plain English for a dealer. Optional, on demand.",
     "inputs": "The rule-based explanation", "outputs": "Friendlier text, or the original if rejected",
     "tools": "None", "guardrails": "Rejected if any record ID is dropped; facts-only prompt; capped length",
     "human": "Dealer chooses to use it", "code": "lead_engine/ai.py"},
    {"id": "A10", "name": "Customer Draft Writer", "kind": "SKILL", "autonomy": "Single call, output validated", "model": "Azure OpenAI GPT-4o",
     "role": "Drafts a short customer message for the dealer to edit. Never sent automatically.",
     "inputs": "Customer need, machine, recommended step, permitted channel", "outputs": "A draft, or a safe template if rejected",
     "tools": "None", "guardrails": "No prices, no promises, no internal IDs; blocked for Do Not Contact; permitted channel only",
     "human": "Dealer edits and sends", "code": "lead_engine/ai.py"},
    {"id": "A11", "name": "Explanation Judge", "kind": "SKILL", "autonomy": "Single call, rubric", "model": "Azure OpenAI GPT-4o",
     "role": "LLM-as-a-judge: checks an explanation against its evidence for missing records and unsupported claims.",
     "inputs": "Evidence IDs and the explanation", "outputs": "Pass/fail verdict, clarity score, comment",
     "tools": "None", "guardrails": "Deterministic citation checks always run next to it; the verdict is a signal, not proof",
     "human": "Reviewer reads the verdict", "code": "lead_engine/ai.py"},
    {"id": "A12", "name": "Dealer Copilot", "kind": "AGENT", "autonomy": "Multi-step tool loop (up to 6 rounds), read-only", "model": "Azure OpenAI GPT-4o",
     "role": "Answers dealer questions by calling read-only tools over the ontology and citing record IDs. The only agent that decides its own next step.",
     "inputs": "A question and the last few messages", "outputs": "A cited answer and the list of tools it used",
     "tools": "list_leads, get_lead, machine_decision, machine_context, portfolio_summary (all read-only)",
     "guardrails": "Dealer scope enforced inside the tools; cannot approve, reject or contact; answers only from tool results",
     "human": "Approvals stay on the approval screen", "code": "lead_engine/copilot.py"},
    {"id": "A13", "name": "MCP Tool Server", "kind": "TOOLS", "autonomy": "None: responds to calls", "model": "None",
     "role": "Exposes the lead engine as tools over the Model Context Protocol: four read tools and two write tools. The voice copilot uses it today; any MCP client could.",
     "inputs": "Tool calls", "outputs": "Tool results",
     "tools": "get_machine_context, list_my_leads, explain_lead, check_rules (read); approve_outreach, record_outcome (write)",
     "guardrails": "Rules enforced inside each tool; approval by voice needs an explicit read-back confirmation; BR03 account-manager rule checked",
     "human": "Write tools are meant for a person's confirmed action", "code": "lead_engine/mcp_server.py"},
    {"id": "A14", "name": "Voice Copilot", "kind": "DIALOG", "autonomy": "Scripted: keyword rules, no LLM", "model": "None",
     "role": "Hands-free dealer dialogue (text mode today; speech-to-text and text-to-speech are plug-in points). Lists leads, explains one, approves after confirmation.",
     "inputs": "Typed or spoken phrases", "outputs": "Spoken or printed replies",
     "tools": "The MCP tool functions", "guardrails": "VR01 read back and confirm; VR02 confirm machine; VR03 never approve what rules block; VR04 hand over on request",
     "human": "A person must say yes before any write", "code": "lead_engine/voice_copilot.py"},
    {"id": "A15", "name": "Draft Critic", "kind": "SKILL", "autonomy": "Single call, adversarial rubric", "model": "Azure OpenAI GPT-4o",
     "role": "Reviews the customer draft before a person is asked to approve it, and says send or revise. "
             "A separate call from the writer on purpose: a model asked to judge its own output agrees with itself.",
     "inputs": "The draft, the facts behind the lead, the consent restriction", "outputs": "send / revise, with the problems listed",
     "tools": "None",
     "guardrails": "Deterministic checks (price, internal IDs, promises of cover, names the machine, length, Do Not Contact) "
                   "run whether or not the model is configured, and they are the ones that can block; the critic advises",
     "human": "The approver sees both verdicts and decides", "code": "lead_engine/ai.py"},
]

# What each agent may do. Y = yes, - = no.
PERMISSIONS_COLS = ["Reads data", "Writes data", "Calls the LLM", "Decides its own steps", "Contacts a customer", "Approves a lead"]
PERMISSIONS: dict[str, list[str]] = {
    "A1": ["Y", "-", "-", "-", "-", "-"], "A2": ["Y", "-", "-", "-", "-", "-"], "A3": ["Y", "-", "-", "-", "-", "-"],
    "A4": ["Y", "-", "-", "-", "-", "-"], "A5": ["Y", "-", "-", "-", "-", "-"], "A6": ["Y", "-", "-", "-", "-", "-"],
    "A7": ["Y", "Y (after a person acts)", "-", "-", "-", "Records it; never decides"], "A8": ["Y", "Y (after a person resumes)", "-", "-", "-", "-"],
    "A9": ["Y", "-", "Y", "-", "-", "-"], "A10": ["Y", "-", "Y", "-", "- (draft only)", "-"], "A11": ["Y", "-", "Y", "-", "-", "-"],
    "A12": ["Y (read-only tools)", "-", "Y", "Y (tool loop)", "-", "-"], "A13": ["Y", "Y (approve / outcome tools)", "-", "-", "-", "Only a person's confirmed call"],
    "A14": ["Y", "Y (after read-back)", "-", "-", "-", "Only after the person says yes"],
    "A15": ["Y", "-", "Y", "-", "-", "- (advises; cannot block or send)"],
}

DEPLOYMENT = [
    ("Pipeline agents A1-A7", "Inside the dashboard process (and the command line)", "Starts with the app; engine run is cached once per as-of date and shared by all browser sessions", "1 each"),
    ("LLM skills A9-A11, A15 and Dealer Copilot A12", "Inside the dashboard process; call Azure OpenAI GPT-4o over HTTPS", "Only when a person clicks; stateless, one request per click", "No standing instance"),
    ("Lead Workflow A8", "Python / LangGraph, in-memory state", "On demand: python -m lead_engine.workflow. The dashboard approvals use the ledger directly", "On demand"),
    ("MCP Tool Server A13", "Separate process over stdio", "On demand: python -m lead_engine.mcp_server. Not started by the dashboard", "On demand"),
    ("Voice Copilot A14", "Command-line session", "On demand: python -m lead_engine.voice_copilot DLR01", "On demand"),
]

COLLAB = [
    ("1", "A1 Data Steward", "Loads and checks the workbook; logs findings"),
    ("2", "A2 Ontology Builder", "Builds the graph; hands each machine's context onward"),
    ("3", "A3 Signal Correlator", "Combines evidence by machine and subsystem (45 days)"),
    ("4", "A4 Rules Engine", "Gates, suppressions, review tasks, eligibility; decides the outcome"),
    ("5", "A5 Scoring Agent + A6 Explainer", "Scores, picks the offer, writes the cited explanation"),
    ("6", "A9-A11 LLM skills (optional)", "Dealer asks for a rewrite, a draft or a review; guards check the output"),
    ("7", "A12 Dealer Copilot (optional)", "Dealer asks questions; it calls read-only tools and cites records"),
    ("8", "A15 Draft Critic (optional)", "Reads the draft back against the facts and says send or revise before anyone is asked to approve"),
    ("9", "Human", "Reviews evidence, approves or rejects (reason required), edits and sends the draft"),
    ("10", "A7 Approval Ledger", "Records the decision and the hash of the exact wording approved, then the outcome, linked to the source signals"),
]

# Which self-test areas belong to which agent (for live "evidence" numbers)
AREA_TO_AGENT = {"Rewrite guard": "A9 Explanation Rewriter", "Draft guard": "A10 Customer Draft Writer / A15 Draft Critic", "Consent (BR03)": "A4 Rules Engine / A10 Draft Writer",
                 "Copilot scope": "A12 Dealer Copilot", "Human approval gate": "A7 Approval Ledger"}
FEATURE_AGENT = {"rewrite": "A9 Explanation Rewriter", "draft": "A10 Customer Draft Writer", "judge": "A11 Explanation Judge",
                 "copilot": "A12 Dealer Copilot", "critic": "A15 Draft Critic", "connection_test": "(connection test)"}


def _count(path: str, pattern: str) -> int:
    try:
        return len(re.findall(pattern, (ROOT / path).read_text(encoding="utf-8")))
    except OSError:
        return 0


def counts() -> dict[str, int]:
    """Numbers read from the code so the page cannot drift from it."""
    from lead_engine.copilot import TOOLS
    kinds = [a["kind"] for a in AGENTS]
    return {"components": len(AGENTS), "llm_powered": sum(k in ("SKILL", "AGENT") for k in kinds), "llm_agents": kinds.count("AGENT"),
            "llm_skills": kinds.count("SKILL"), "deterministic": kinds.count("DET"), "workflows": kinds.count("FLOW"),
            "copilot_tools": len(TOOLS), "mcp_tools": _count("lead_engine/mcp_server.py", r"@server\.tool\(\)"),
            "workflow_nodes": _count("lead_engine/workflow.py", r"g\.add_node\("), "autonomous_write_actions": 0}
