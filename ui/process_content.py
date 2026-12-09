"""About Project > Process and ROI: the content and the arithmetic, kept apart from the page so the numbers can be tested.

Shape follows the warranty-adjudication process sheet: an AS-IS table (manual steps, minutes), a TO-BE agentic table (DealerPulse
components, seconds), editable assumptions, a summary, and an ROI. Process analysed: ONE MACHINE going from raw signals to a dealer
follow-up that a person has approved.

All step times, build days and rates are ILLUSTRATIVE ESTIMATES for discussion. Replace them with measured values (time study, time
sheets) before quoting a business case. The shares of machines that become a lead or a review are live, from the engine run.
"""
from __future__ import annotations

# applies: "all" = every machine, "lead" = only machines that become a lead, "review" = only machines that stop for a review task.
# AS-IS: (no, title, details, owner, exec_mins, wait_mins, interaction, event, applies, rule)
AS_IS = [
    (1, "Pull signals from each system", "Exports telematics alerts, repair orders, inspections and quotes from four systems into a spreadsheet",
     "Dealer rep", 12, 240, "Several systems + Excel export", "Signals gathered", "all", "-"),
    (2, "Match records to the machine and customer", "Re-keys serial numbers and matches by hand; mismatches found late",
     "Dealer rep", 10, 30, "Excel lookups", "Machine matched", "all", "BR02"),
    (3, "Check ownership, status and dealer", "Looks up the asset master: operating, owned by this customer, assigned to this dealer",
     "Dealer rep", 5, 30, "Asset master lookup", "Machine gate passed", "all", "BR01, BR02"),
    (4, "Check customer consent", "Looks up Do Not Contact and Account Manager Only in the CRM",
     "Dealer rep", 4, 60, "CRM lookup", "Consent checked", "all", "BR03"),
    (5, "Combine related events by subsystem", "Reads dates and groups alerts, inspections and quotes on the same machine inside 45 days",
     "Dealer rep", 15, 30, "Manual comparison", "Evidence combined", "all", "BR04, BR08"),
    (6, "Check repairs, quotes and warranty", "Looks for an open repair, a live or declined quote, and warranty cover before treating it as a lead",
     "Dealer rep", 10, 60, "DMS + warranty lookups", "Suppressions checked", "all", "BR05-BR07, BR13"),
    (7, "Check contract and maintenance", "Checks contract age, hours and expiry, and whether service is due",
     "Dealer rep", 8, 30, "Contract system lookup", "Contract and service checked", "all", "BR09-BR12"),
    (8, "Decide: lead, no lead, or unsure", "Applies the rules from memory; ownership, consent or match doubts are noted for later",
     "Dealer rep", 6, 240, "Rule document (manual)", "Initial decision made", "all", "BR14"),
    (9, "Escalate an uncertain case", "Emails the manager with the facts and waits for an answer",
     "Aftersales manager", 6, 480, "Email / chat", "Case escalated", "review", "BR14"),
    (10, "Rank leads by gut feel", "Orders the list by urgency and value without a repeatable score",
     "Dealer rep", 5, 60, "Spreadsheet sort", "Lead ranked", "lead", "-"),
    (11, "Write why this is a lead", "Types the explanation and copies record IDs and dates from each system",
     "Dealer rep", 8, 30, "Word / email", "Explanation written", "lead", "BR15"),
    (12, "Get approval", "Sends the case to the manager or account manager and waits",
     "Aftersales manager", 6, 480, "Email", "Lead approved", "lead", "BR03"),
    (13, "Draft and check the customer message", "Writes the message, then checks it for prices, promises and consent",
     "Dealer rep", 10, 120, "Email / CRM", "Message drafted", "lead", "BR03"),
    (14, "Log in the CRM", "Records the decision, reason and who approved it",
     "Dealer rep", 5, 0, "CRM manual entry", "Decision recorded", "lead", "-"),
]

# TO-BE: (no, title, details, owner, component, exec_secs, wait_secs, human, interaction, event, applies, rule)
TO_BE = [
    (1, "Load and clean the extracts", "Types and normalises every column; every fix is a logged data-quality finding",
     "Data Steward", "A1", 2, 0, False, "Workbook read", "Signals gathered", "all", "-"),
    (2, "Link every record to its machine", "Builds the machine-centred graph so one query returns everything known about the machine",
     "Ontology Builder", "A2", 1, 0, False, "Graph query", "Machine matched", "all", "BR02"),
    (3, "Combine evidence", "Groups events, inspections, repairs and quotes by subsystem inside 45 days, keeping every record ID",
     "Signal Correlator", "A3", 1, 0, False, "Fixed code", "Evidence combined", "all", "BR04, BR08"),
    (4, "Apply the business rules", "Runs ownership, consent, suppression, warranty, maintenance and contract rules; opens a review task when unsure",
     "Rules Engine", "A4", 1, 0, False, "Rules engine (tested)", "Decision made", "all", "BR01-BR14"),
    (5, "Score and rank", "Scores 0-100 from severity, corroboration, value, urgency and recency; picks the offer",
     "Scoring Agent", "A5", 1, 0, False, "Fixed code", "Lead ranked", "lead", "-"),
    (6, "Explain with record IDs", "Writes the explanation citing every source record, rule checked and approver needed",
     "Explainer", "A6", 1, 0, False, "Fixed code", "Explanation written", "lead", "BR15"),
    (7, "Review the uncertain case", "Review task shows the reason; a person resolves it instead of outreach happening",
     "Aftersales manager", "Human gate", 120, 7200, True, "Review screen", "Case resolved", "review", "BR14"),
    (8, "Approve the lead", "Workflow pauses; approver reads the explanation and approves or rejects",
     "Approver", "A8 + Human gate", 60, 3600, True, "Approval screen", "Lead approved", "lead", "BR03"),
    (9, "Draft and check the message", "GPT-4o drafts; a separate critic and fixed checks look for prices, promises, internal IDs and consent",
     "Draft Writer + Critic", "A10 + A14", 9, 0, False, "GPT-4o + fixed checks", "Message drafted", "lead", "BR03"),
    (10, "Edit and send the message", "Dealer edits the draft and sends it; nothing is sent automatically",
     "Dealer rep", "Human", 60, 0, True, "Dealer screen", "Customer contacted", "lead", "-"),
    (11, "Record the audit trail", "Stores who approved, role, reason, time and the evidence it was based on",
     "Approval Ledger", "A7", 1, 0, False, "SQLite write", "Decision recorded", "lead", "-"),
]

# What it took to build: (capability, replaces AS-IS steps, DealerPulse component, build person-days, ease, why)
BUILD = [
    ("Load and clean data", "1-2", "A1 Data Steward", 3, "Easy", "Standard pandas work; the effort is the data-quality log"),
    ("Machine-centred ontology", "2-3", "A2 Ontology Builder", 5, "Medium", "Choosing node types and relationships is the design work"),
    ("Signal correlation", "5", "A3 Signal Correlator", 4, "Medium", "45-day window and subsystem matching need careful edge cases"),
    ("Business rules BR01-BR15", "3-4, 6-8", "A4 Rules Engine", 10, "Medium", "Fifteen rules, each with tests; the largest single piece"),
    ("Scoring and offers", "10", "A5 Scoring Agent", 3, "Easy", "Weighted sum in config; weights are tuned with the business"),
    ("Explanations", "11", "A6 Explainer", 2, "Easy", "Template over data the graph already holds"),
    ("Approval ledger and gate", "9, 12, 14", "A7 Approval Ledger", 4, "Medium", "Gate enforced in the data layer so no screen can skip it"),
    ("Pausing workflow", "9, 12", "A8 LangGraph workflow", 3, "Medium", "interrupt() and resume; tested pause and resume"),
    ("GPT-4o skills with guards", "11, 13", "A9-A11, A14", 4, "Medium", "The model is easy; the guards that reject bad output are the work"),
    ("Dealer Copilot", "1-8 (questions)", "A12 Copilot", 5, "Hard", "Read-only tools and dealer scope enforced inside each tool"),
    ("MCP tool server", "all (from other tools)", "A13 MCP Tool Server", 3, "Medium", "Same rules behind a standard tool interface"),
    ("Dashboard and reports", "10", "ui/ pages", 8, "Medium", "Pages, diagrams, human review screen, export"),
    ("Tests and evaluation", "-", "tests/", 6, "Medium", "40-machine benchmark, guard self-tests, cost tracking"),
]

DEFAULTS = {
    "machines": 40,             # machines in scope; the demo workbook has 40
    "cycles": 12,               # review cycles per year (monthly)
    "rate_hour": 35.0,          # loaded cost of one staff hour, USD
    "rate_day": 400.0,          # cost of one build person-day, USD
    "llm_per_lead": 0.03,       # Azure OpenAI cost per lead (rewrite + draft + critic), USD
    "hosting_year": 2400.0,     # hosting and support per year, USD
    "day_mins": 480,            # working minutes per business day
}


def shares(machines: int, leads: int, reviews: int) -> dict[str, float]:
    """Fraction of machines that need each kind of step. Live from the engine run."""
    n = max(machines, 1)
    return {"all": 1.0, "lead": min(leads / n, 1.0), "review": min(reviews / n, 1.0)}


def as_is_totals(sh: dict[str, float], day_mins: int = 480) -> dict[str, float]:
    """Per machine: staff minutes, waiting minutes and elapsed business days, each step weighted by how often it applies."""
    ex = sum(s[4] * sh[s[8]] for s in AS_IS)
    wt = sum(s[5] * sh[s[8]] for s in AS_IS)
    return {"staff_mins": ex, "wait_mins": wt, "days": (ex + wt) / day_mins}


def to_be_totals(sh: dict[str, float], day_mins: int = 480) -> dict[str, float]:
    """Per machine: agent seconds, expected human seconds, waiting and elapsed days. Waiting is the human queue only."""
    agent = sum(s[5] * sh[s[10]] for s in TO_BE if not s[7])
    human = sum(s[5] * sh[s[10]] for s in TO_BE if s[7])
    wait = sum(s[6] * sh[s[10]] for s in TO_BE)
    return {"agent_secs": agent, "human_secs": human, "wait_mins": wait / 60, "days": ((agent + human + wait) / 60) / day_mins}


def build_days() -> int:
    return sum(b[3] for b in BUILD)


def roi(sh: dict[str, float], leads: int, machines: int, a: dict) -> dict[str, float]:
    """Yearly saving, build and run cost, payback and return. `leads` is the lead count for the machines in scope, scaled by share."""
    asis, tobe = as_is_totals(sh, a["day_mins"]), to_be_totals(sh, a["day_mins"])
    runs = a["machines"] * a["cycles"]
    hours_before = asis["staff_mins"] * runs / 60
    hours_after = tobe["human_secs"] * runs / 3600
    saved_hours = hours_before - hours_after
    saving = saved_hours * a["rate_hour"]
    run_cost = a["hosting_year"] + a["llm_per_lead"] * sh["lead"] * runs
    build = build_days() * a["rate_day"]
    net = saving - run_cost
    return {"hours_before": hours_before, "hours_after": hours_after, "saved_hours": saved_hours, "saving": saving,
            "run_cost": run_cost, "build": build, "net_year": net,
            "payback_months": (build / net * 12) if net > 0 else float("inf"),
            "roi_y1": (net - build) / build if build else 0.0, "roi_y3": (3 * net - build) / build if build else 0.0,
            "ftes_freed": saved_hours / 1800}  # ~1,800 productive hours per person-year
