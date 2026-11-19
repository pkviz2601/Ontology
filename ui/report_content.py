"""Plain text shared by the Evaluation page and the HTML report (no Streamlit imports)."""

RISKS = [
        ("Contacting a customer who opted out", "Do Not Contact suppresses the machine before any lead exists; drafts blocked", "BR03 in rules.py; ai.py", "Guard self-test, benchmark"),
        ("Outreach without approval", "Approval gate in the data layer; outcome only after approval", "store.py", "Guard self-test (3 bypass attempts refused)"),
        ("AI invents facts or drops evidence", "Record-ID guard on rewrites; judge plus deterministic citation check", "ai.py", "Guard self-test; live evaluation"),
        ("AI promises a price or leaks internal IDs", "Draft guard rejects prices and internal IDs; template fallback", "ai.py", "Guard self-test"),
        ("One dealer sees another's customers", "Dealer scope enforced inside copilot tools", "copilot.py", "Guard self-test"),
        ("Copilot takes an action", "All copilot tools are read-only; approvals only on the approval screen", "copilot.py", "Guard self-test (0 write tools)"),
        ("Duplicate or wasted follow-ups", "BR04-BR07 consolidate and suppress open repairs and live quotes", "rules.py", "Benchmark: 40/40, zero false alarms for LEAD"),
        ("Wrong dealer routing", "BR02 routes to assigned dealer; mismatch creates a review task", "rules.py", "Benchmark"),
        ("A lead nobody can explain", "BR15: every lead cites record IDs, rules and approver", "explain.py", "Score integrity checks"),
        ("Score weights are wrong", "Weights visible and editable; stability tested; outcomes feed calibration", "config.yaml; this page", "Sensitivity analysis"),
        ("Rule changes silently change results", "Changes are previewed with impact before saving; benchmark shows differences", "Business rules tab", "Impact preview; benchmark"),
        ("GPT-4o cost grows unnoticed", "Per-call logging, token caps, no automatic AI calls", "llm.py; this page", "Measured usage"),
        ("Poor source data", "Data-quality log, surfaced per machine", "ingest.py", "Data quality tab"),
]

DATA_SENT = [
        ("Rewrite / Judge", "The lead explanation: machine, customer name and ID, record IDs, evidence text, rules"),
        ("Customer draft", "Customer name, contact person's name, machine model and serial, dealer name, plain issue summary. No email addresses or phone numbers"),
        ("Copilot", "Your question and the tool results it asks for (machine facts, consent restriction, evidence). No contact details"),
]

OPEN_ITEMS = [
    'Enforce approver role inside `store.approve`, and use real sign-in for identity',
    'Independent benchmark: expected outcomes agreed by dealer staff, not derived from the rules',
    'Record won/lost outcomes, then validate and retune the score weights against them',
    'Persistent approval workflow state and notifications/SLAs for unapproved leads',
    'Alerting on cost, failure rate and latency from the usage log',
    'Privacy review of data sent to the model',
]
