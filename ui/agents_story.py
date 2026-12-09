"""The story of the agents, for the Agents tab and the report (no Streamlit imports): the chapters, what each component
reads and does, how the Rules Engine differs from the AI agent, and why the split matters.

Facts about each component live in `agents_content.AGENTS`; this file adds the narrative around them."""
from __future__ import annotations

# the chapters, in the order a machine's data travels: (chapter, agents, what happens, why it is built that way)
CHAPTERS = [
    ("1 · Build the facts", "A1 · A2 · A3",
     "The Data Steward cleans the extracts, the Ontology Builder joins every record to its machine, and the Signal Correlator groups the evidence that belongs together.",
     "A lead is only as good as its facts. Plain code makes the same facts every run, and every record keeps its ID so it can be cited later."),
    ("2 · Decide", "A4 · A5 · A6",
     "The Rules Engine applies BR01-BR15 and picks an outcome; the Scoring Agent ranks the leads; the Explainer writes the cited reasons.",
     "Eligibility, consent, suppression, routing and priority are business decisions with real consequences. They must be exact, testable and identical every time, so no model is allowed near them."),
    ("3 · Help with words", "A9 · A10 · A11 · A14",
     "Four single-call GPT-4o skills rewrite an explanation, draft a customer message, judge an explanation and critique the draft.",
     "Wording is where a language model really helps and where a mistake is cheap to catch: each output is checked by code and read by a person before it matters."),
    ("4 · Answer questions", "A12 · A13",
     "The Dealer Copilot looks things up through read-only tools; the MCP server offers guarded tools to any MCP client.",
     "Dealers ask open questions that no fixed screen anticipates. This is the one place a model chooses its own next step, and it can only read."),
    ("5 · Pause and remember", "A8 · A7",
     "The workflow stops at the human gate; the Approval Ledger records who approved what, why and when, and enforces the gate in the data layer.",
     "The decision belongs to a person. The ledger makes that provable, so nothing reaches a customer without a name on it."),
]

# what each component touches: (reads, how it traverses the data, writes)
DATA_PATH: dict[str, tuple[str, str, str]] = {
    "A1": ("The Excel case workbook, 12 data sheets", "Row by row through every sheet, once per run", "Clean tables and a data-quality log, in memory"),
    "A2": ("The clean tables", "Links every row to its Machine through named relationships (OWNS, COVERED_BY, RAISED, ...)", "The graph: typed nodes and edges, in memory"),
    "A3": ("One MachineContext: the machine's neighbourhood in the graph", "Machine by machine, then subsystem by subsystem, inside a rolling 45-day window", "Evidence clusters with source record IDs, in memory"),
    "A4": ("One evidence cluster plus the machine's owner, consent, warranty, contracts, open repairs and open quotes", "Machine by machine; BR01-BR15 in a fixed order, first matching outcome wins", "An outcome and the rule results behind it, in memory"),
    "A5": ("Qualified clusters and the quote amounts behind them", "Lead by lead, five factors each", "Score, breakdown, band and offer, in memory"),
    "A6": ("The decision, its cluster and the machine context", "Lead by lead, rule results in order", "The BR15 explanation text"),
    "A7": ("Decisions, approvals, outcomes, GPT-4o usage", "Append-only: one row per action, in one transaction", "SQLite tables: decisions, approvals, outcomes, llm_usage, llm_eval"),
    "A8": ("One machine ID", "Five graph nodes in order: load_context, correlate, decide, human_approval, record", "Nothing until a person resumes it, then an approval row"),
    "A9": ("One lead's explanation", "None: a single call about one lead, no data search", "Plain-English text, or the original if rejected"),
    "A10": ("One lead's need, machine, offer and permitted channel", "None: a single call about one lead", "A draft that is never sent"),
    "A11": ("One lead's evidence IDs and its explanation", "None: a single call about one lead", "A verdict and a clarity score"),
    "A12": ("The engine's results, through five read-only tools", "Chooses its own path: up to 6 rounds of list_leads, get_lead, machine_decision, machine_context, portfolio_summary, scoped to the dealer", "An answer with record IDs. Nothing is written"),
    "A13": ("The engine, through four read tools", "One tool call at a time, as asked by the client", "An approval or an outcome, only through the two write tools and only after the rules agree"),
    "A14": ("A draft, the facts behind the lead and the consent restriction", "None: a single call about one draft", "send / revise with the problems listed"),
}

# the verbs: what the component actually does
ACTIONS: dict[str, str] = {
    "A1": "Load · type · normalise · log findings", "A2": "Link · build the graph", "A3": "Group · window · keep IDs",
    "A4": "Gate · suppress · route · create review tasks", "A5": "Score · band · choose the offer", "A6": "Explain · cite",
    "A7": "Record · enforce the gate · audit", "A8": "Run in order · pause · resume",
    "A9": "Rewrite", "A10": "Draft", "A11": "Judge", "A12": "Look up · cite · answer",
    "A13": "Serve read tools · serve two guarded write tools", "A14": "Critique the draft",
}

# the contrast the tab is about: the Rules Engine (A4) against an LLM agent (A12). (dimension, rules engine, llm agent)
COMPARE = [
    ("Job", "Decides what is allowed and what happens next", "Answers questions and helps with wording"),
    ("How it works", "Fixed, written rules (BR01-BR15) in a fixed order", "A model reads the question and picks which read-only tool to call next"),
    ("Same input, same output?", "Always. Replaying the data gives the same outcome", "Not guaranteed. Wording and the path it takes can vary"),
    ("Can it change an outcome?", "Yes. It is the outcome", "Never. It only reads"),
    ("How it can be wrong", "A rule is missing or mis-set. The mistake is visible and repeatable, so it can be found and fixed",
     "It can sound right and be wrong. The mistake is hard to predict, so it is boxed in instead"),
    ("How it is tested", "40 expected outcomes, one per machine, plus a test per rule", "Guard self-tests with bad outputs, and a live evaluation"),
    ("Who can see why", "Anyone: each rule result carries its reason and record IDs", "Only through the tools it called and the IDs it cites"),
    ("Cost and speed", "Free, instant", "Paid per token, takes seconds"),
    ("Who stays accountable", "The business owner of the rules", "The person who reads and uses the answer"),
]

# similarities matter as much as the differences
SHARED = [
    "**Same facts.** Both read from the same ontology and the same engine results; neither reads the spreadsheets.",
    "**Both propose, neither decides for the customer.** Not one component can contact a customer or approve a lead.",
    "**Both stay inside the human gate.** Whatever either produces reaches a customer only after a person approves.",
    "**Both are tested and logged.** The rules by expected outcomes, the model by guard self-tests and a usage log with cost.",
]

IMPORTANCE = [
    "**The split is the safety design.** Everything with a consequence is code that behaves the same every time; the model is kept to the places where being a little wrong is cheap and gets caught.",
    "**Fewer agents means fewer surprises.** Only 1 of 14 components decides its own next step, and it is read-only.",
    "**Each component has one job and one limit,** so when something is wrong you know which one to open.",
    "**A model never marks its own work.** The Draft Critic is a separate call from the writer, and code-based checks run whether or not the model is available.",
    "**The people stay in control.** Agents shorten the work to a decision; they never make it.",
]
