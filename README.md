<div align="center">

# 📈 DealerPulse
### Aftersales Lead Intelligence · Ontology + Agentic AI

**Turn twelve disconnected extracts into a ranked, explained, dealer-routed list of follow-ups, and let a person approve every one before any customer is contacted.**

[![Live portal](https://img.shields.io/badge/Live_portal-Azure-0078D4?logo=microsoftazure&logoColor=white)](https://ontology-lead-fpdahehxcshzapec.eastus-01.azurewebsites.net/)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![LangGraph](https://img.shields.io/badge/Workflow-LangGraph-1C3C3C)
![GPT-4o](https://img.shields.io/badge/AI-Azure_OpenAI_GPT--4o-412991)
![MCP](https://img.shields.io/badge/Tools-MCP-black)
![Tests](https://img.shields.io/badge/tests-255-brightgreen)

**[🚀 Open the live portal](https://ontology-lead-fpdahehxcshzapec.eastus-01.azurewebsites.net/)**

<img src="docs/screenshots/lead-engine--01-lead-queue.jpg" alt="DealerPulse lead queue" width="900">

</div>

---

## ✨ The idea in 30 seconds

Dealers receive aftersales signals from many systems: telematics alerts, repair orders, inspections, quotes, contracts, customer conversations. **No single row is a lead.** A lead appears only when evidence about the *same machine* is connected, checked against business rules, and explained.

```
12 disconnected extracts ─► Ontology (machine-centred graph) ─► 15 business rules as code
        ─► score 0-100 ─► plain-English explanation ─► HUMAN APPROVES ─► ranked list per dealer
```

> **The LLM never decides.** Eligibility, consent, suppression, scoring and routing are deterministic code. GPT-4o only writes and reviews text, and every output is guarded. No agent can contact a customer or approve a lead on its own.

### Results on the Case1 dataset (as of 3 Nov 2026)

| 🔧 Machines evaluated | 🎯 Leads created | 🏢 Dealers with leads | 👀 Human review tasks | 🛑 Correctly not pursued |
|:---:|:---:|:---:|:---:|:---:|
| **40** | **16** | **4** | **6** | **18** |

Zero outreach to restricted customers · all 40 expected outcomes matched · 255 automated tests.

---

## 🖼️ Tour of the portal

The portal has four pages. Every figure shown is computed by the engine run, not typed text. All data is fictional training data. Click any image to see the full-length page.

### 1 · About Project: the whole story in 14 tabs

A self-documenting page that walks a newcomer from the business problem to the testing assumptions.

| | |
|---|---|
| [<img src="docs/screenshots/about--01-objective.jpg" width="440">](docs/screenshots/full/about--01-objective.jpg) **Objective**: the problem (duplicate follow-ups, contacting the wrong customer) and what the dealer gets. | [<img src="docs/screenshots/about--02-solution.jpg" width="440">](docs/screenshots/full/about--02-solution.jpg) **Solution**: how evidence becomes a decision. |
| [<img src="docs/screenshots/about--03-roles-and-workflows.jpg" width="440">](docs/screenshots/full/about--03-roles-and-workflows.jpg) **Roles and workflows**: who does what, and who must approve. | [<img src="docs/screenshots/about--04-data.jpg" width="440">](docs/screenshots/full/about--04-data.jpg) **Data**: the 12 source sheets and their quality. |
| [<img src="docs/screenshots/about--05-ontology.jpg" width="440">](docs/screenshots/full/about--05-ontology.jpg) **Ontology**: the machine-centred graph that links every signal. | [<img src="docs/screenshots/about--06-data-schema.jpg" width="440">](docs/screenshots/full/about--06-data-schema.jpg) **Data schema**: tables, keys and relationships. |
| [<img src="docs/screenshots/about--07-business-rules.jpg" width="440">](docs/screenshots/full/about--07-business-rules.jpg) **Business rules**: BR01 to BR15, each with its reason. | [<img src="docs/screenshots/about--08-scoring.jpg" width="440">](docs/screenshots/full/about--08-scoring.jpg) **Scoring**: the 0-100 score, bands and follow-up targets. |
| [<img src="docs/screenshots/about--09-architecture.jpg" width="440">](docs/screenshots/full/about--09-architecture.jpg) **Architecture**: components and how they connect. | [<img src="docs/screenshots/about--10-agents.jpg" width="440">](docs/screenshots/full/about--10-agents.jpg) **Agents**: 14 components, only 1 true agent, 0 able to act alone. |
| [<img src="docs/screenshots/about--11-ai-and-guardrails.jpg" width="440">](docs/screenshots/full/about--11-ai-and-guardrails.jpg) **AI and guardrails**: what GPT-4o does, and what stops it going wrong. | [<img src="docs/screenshots/about--12-human-in-the-loop.jpg" width="440">](docs/screenshots/full/about--12-human-in-the-loop.jpg) **Human in the Loop**: the approval gate that nothing skips. |
| [<img src="docs/screenshots/about--13-process-and-roi.jpg" width="440">](docs/screenshots/full/about--13-process-and-roi.jpg) **Process and ROI**: the before/after process and the value case. | [<img src="docs/screenshots/about--14-testing-and-assumptions.jpg" width="440">](docs/screenshots/full/about--14-testing-and-assumptions.jpg) **Testing and assumptions**: what is tested and what is assumed. |

### 2 · Lead Engine: the dealer's daily workspace

KPIs for machines evaluated, leads, urgent leads and data-quality findings, then six tabs. Urgent leads are pinned to the top and the rest are ranked by score.

| | |
|---|---|
| [<img src="docs/screenshots/lead-engine--01-lead-queue.jpg" width="440">](docs/screenshots/full/lead-engine--01-lead-queue.jpg) **Lead queue**: ranked leads with reason, customer, subsystem and offer. | [<img src="docs/screenshots/lead-engine--02-lead-detail-and-approval.jpg" width="440">](docs/screenshots/full/lead-engine--02-lead-detail-and-approval.jpg) **Lead detail and approval**: evidence with record IDs, GPT-4o rewrite, customer draft, critic, approve or reject. |
| [<img src="docs/screenshots/lead-engine--03-ask-the-copilot.jpg" width="440">](docs/screenshots/full/lead-engine--03-ask-the-copilot.jpg) **Ask the copilot**: chat over read-only tools, scoped to the dealer, citing record IDs. | [<img src="docs/screenshots/lead-engine--04-all-machines.jpg" width="440">](docs/screenshots/full/lead-engine--04-all-machines.jpg) **All machines**: all 40 decisions, including why 18 were correctly not pursued. |
| [<img src="docs/screenshots/lead-engine--05-approvals-and-outcomes.jpg" width="440">](docs/screenshots/full/lead-engine--05-approvals-and-outcomes.jpg) **Approvals and outcomes**: the audit ledger of decisions and results. | [<img src="docs/screenshots/lead-engine--06-data-quality.jpg" width="440">](docs/screenshots/full/lead-engine--06-data-quality.jpg) **Data quality**: findings logged while cleaning the extracts. |

### 3 · Live Demo: change one cell, watch the decision change

Five machines cover every kind of answer the engine gives. Five scenarios copy the workbook, change **one cell** and re-run. Each states the outcome it expects, and the test suite fails if the engine stops agreeing.

| | |
|---|---|
| [<img src="docs/screenshots/live-demo--01-five-machines.jpg" width="440">](docs/screenshots/full/live-demo--01-five-machines.jpg) **Five machines**: a guided tour of the outcome types. | [<img src="docs/screenshots/live-demo--02-change-the-data.jpg" width="440">](docs/screenshots/full/live-demo--02-change-the-data.jpg) **Change the data**: warranty expiring, repair closing, quote chased, budget declined, unknown consent (fails closed). |
| [<img src="docs/screenshots/live-demo--03-inject-an-alert.jpg" width="440">](docs/screenshots/full/live-demo--03-inject-an-alert.jpg) **Inject an alert**: a simulated Critical alert jumps to the top (fast lane). | [<img src="docs/screenshots/live-demo--04-time-travel.jpg" width="440">](docs/screenshots/full/live-demo--04-time-travel.jpg) **Time travel**: move the as-of date and watch windows open and close. |
| [<img src="docs/screenshots/live-demo--05-reset.jpg" width="440">](docs/screenshots/full/live-demo--05-reset.jpg) **Reset**: back to the shipped data; the real workbook is never written to. | |

### 4 · Evaluation and Cost: proof, not promises

| | |
|---|---|
| [<img src="docs/screenshots/evaluation--01-confidence-summary.jpg" width="440">](docs/screenshots/full/evaluation--01-confidence-summary.jpg) **Confidence summary**: one view of how far to trust the system. | [<img src="docs/screenshots/evaluation--02-outcome-accuracy.jpg" width="440">](docs/screenshots/full/evaluation--02-outcome-accuracy.jpg) **Outcome accuracy**: engine vs the 40 expected outcomes. |
| [<img src="docs/screenshots/evaluation--03-score-evaluation.jpg" width="440">](docs/screenshots/full/evaluation--03-score-evaluation.jpg) **Score evaluation**: sanity and sensitivity checks on scoring. | [<img src="docs/screenshots/evaluation--04-agent-validation.jpg" width="440">](docs/screenshots/full/evaluation--04-agent-validation.jpg) **Agent validation**: per-agent checks against their allowed duties. |
| [<img src="docs/screenshots/evaluation--05-llm-evaluation.jpg" width="440">](docs/screenshots/full/evaluation--05-llm-evaluation.jpg) **LLM evaluation**: guard self-tests and live GPT-4o judging. | [<img src="docs/screenshots/evaluation--06-llm-cost.jpg" width="440">](docs/screenshots/full/evaluation--06-llm-cost.jpg) **LLM cost**: tokens and spend per feature. |
| [<img src="docs/screenshots/evaluation--07-risks-and-controls.jpg" width="440">](docs/screenshots/full/evaluation--07-risks-and-controls.jpg) **Risks and controls**: what could go wrong and what prevents it. | |

---

## 🧠 Why it is built this way

| Principle | What it means |
|---|---|
| **Ontology first** | Everything hangs off the *machine*. Signals are correlated by machine and subsystem over a rolling 45-day window (BR04). |
| **Rules as code** | BR01 to BR15 are plain, tested functions: gates, suppressions, consent, eligibility. Same data in, same answer out. |
| **AI where wording matters** | 4 single-call GPT-4o skills (rewrite, draft, judge, critic) and 1 tool-using copilot. A guard rejects any rewrite that drops a record ID. Prompt payloads are fenced so a spreadsheet cell cannot become an instruction. |
| **Human gate** | A person approves before any customer contact. Approvals live in an SQLite ledger and decisions lock once an outcome exists. |
| **Fails closed** | An unrecognised consent value blocks outreach instead of guessing. |
| **Works without AI** | With no key configured, every AI feature switches off and the rule-based text is used. |

**Stack:** Python · pandas · networkx · Streamlit · LangGraph · MCP · SQLite · Azure OpenAI GPT-4o · pytest · Docker (Azure App Service)

📄 More: [Project document](docs/DealerPulse_Project_Document.md) · [Issues and test cases](docs/DealerPulse_Issues_and_Test_Cases.xlsx)

---

# 🛠️ Developer guide

The rest of this file is the technical reference for running, testing and extending the engine.

## 1. Prerequisites

| Item | Needed for |
| --- | --- |
| Python 3.11+ (with pip and venv) | Everything |
| `data/Case1_Aftersales_Lead_Management_Trainee_Data.xlsx` | Input (already included) |
| Packages in `requirements.txt` | Core engine, tests, workflow, dashboard, tool server |
| Azure OpenAI resource with a **GPT-4o deployment** | AI features (copilot, rewrites, drafts, reviews). Everything else runs without it |

No GPU, database server or cloud account is required (SQLite is used locally).

## 2. Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Run

| Command | What it does |
| --- | --- |
| `python run_pipeline.py` | Evaluates all 40 machines; writes `outputs/leads.csv`, `machine_decisions.csv`, `dq_log.csv`, `lead_explanations.md` |
| `python run_pipeline.py --fast-lane AST013 --subsystem Hydraulics` | Injects a simulated Critical alert; the new urgent lead is pinned to the top |
| `python -m pytest -q` | 255 tests: all 40 expected outcomes, every rule, scores, workflow, guards, evaluation, the GPT-4o layer (fake client), every demo scenario, and every dashboard page rendered through Streamlit's own harness |
| `streamlit run app.py` | Dealer dashboard: queue, explanations, GPT-4o rewrite/draft/critic/review, copilot chat, approve/reject, outcomes, and a Live Demo page |
| `python -m lead_engine.workflow AST001` | LangGraph run for one machine: pauses for human approval, then resumes |
| `python -m lead_engine.mcp_server` | MCP tool server (stdio) for any MCP client |

## 4. How it works

```
Excel (12 data sheets)
  -> ingest.py      type, normalize, data-quality log            (step 2)
  -> ontology.py    machine-centred graph (networkx)              (step 3)
  -> signals.py     evidence + 45-day rolling correlation (BR04)  (step 4)
  -> rules.py       BR01-BR15 as code: gates, suppressions        (step 5)
  -> scoring.py     0-100 score, band; offers and routing         (step 6)
  -> explain.py     BR15 explanation (+ optional LLM polish)      (step 7)
  -> store.py       approvals and outcomes linked to signals      (step 8)
  workflow.py (LangGraph) and mcp_server.py wrap the same functions.
```

The LLM never decides eligibility, consent, suppression, scoring or routing. It writes and it
reviews text; a guard rejects any rewrite that drops a record ID, and every prompt payload is
fenced so a spreadsheet cell cannot escape the data block and be read as an instruction.

### Live data

The engine is a pure function of (workbook, config, simulated evidence), so the dashboard caches
its run on a fingerprint of exactly those: the workbook's modification time and size plus the
same for the edited-rules file. Save the workbook in Excel and the next render re-reads it - a
full run over 40 machines takes about a third of a second. The sidebar's **Live data** panel can
also watch the file and refresh on its own, take an uploaded workbook instead, and go back.

The **Live Demo** page turns that into something to show: five machines that between them cover
every kind of answer the engine gives, and five scenarios that copy the workbook, change **one
cell** and re-run - a warranty expiring (BR13), an open repair closing (BR05), a quote chased
yesterday (BR06), a fresh budget decline (BR07), and a consent value nobody recognises (BR03,
which fails closed). Each states the outcome it expects, and `tests/test_scenarios.py` fails if
the engine stops agreeing, so the demo cannot quietly start lying. The shipped workbook is never
written to.

## 5. Project layout

```
config.yaml                 as-of date, rule windows, scoring weights, LLM provider
run_pipeline.py             command-line run
app.py                      Streamlit entrypoint: page wiring only
ui/runtime.py               cached engine run, store, LLM, acting identity, and the sidebar
ui/                         one module per page, plus diagrams.py (Graphviz DOT strings)
lead_engine/
  config.py models.py       configuration and data classes
  ingest.py ontology.py     load, normalize, data quality; ontology graph
  signals.py rules.py       correlation; BR01-BR15
  scoring.py explain.py     score and band; BR15 explanation
  llm.py                    Azure OpenAI GPT-4o client (keys from .env / secrets)
  ai.py                     GPT-4o rewrite, customer draft, draft critic, LLM-as-a-judge (with guards)
  copilot.py                GPT-4o copilot with read-only tool calling
  engine.py                 pipeline + fast lane
  source.py                 where the data comes from, and how we know it changed
  scenarios.py              demo scenarios: one-cell edits to a sandboxed copy of the workbook
  principal.py              who is acting; identity is never a tool argument
  store.py                  SQLite: decisions, approvals, outcomes
  workflow.py               LangGraph with human-approval interrupt
  evaluation.py             accuracy, score checks, sensitivity, guard self-test, live GPT-4o evaluation, cost
  mcp_server.py             MCP tools (works with mcp 1.x FastMCP and 2.x MCPServer)
tests/                      expected_outcomes.csv + rule, workflow and guard tests
```

## 6. Design interpretations (state these when presenting)

- As-of date 3 Nov 2026 (configurable in `config.yaml`).
- BR04 uses a rolling 45-day window; older quotes on the same subsystem link to newer evidence (BR06/BR07).
- IDs with an H prefix (ROH, INH, TEH) are routine history: kept for BR09, not treated as new evidence.
- Standalone maintenance leads only where hours reach the due point or an inspection confirms it;
  date-only overdue machines get maintenance as a secondary offer.
- Warranty-covered wear items (Brakes, Tires) go to review unless already quoted as customer-pay.
- Expired contracts are re-offered only when they expired within 60 days, BR10 passes and there is no known open condition (BR11).
- Scoring weights and priority-band follow-up targets are proposals; tune them in `config.yaml`.

## 7. Connecting Azure OpenAI GPT-4o

1. In the Azure portal, open your Azure OpenAI resource and note the **endpoint** and a **key**
   (Keys and Endpoint). In Azure AI Foundry, note the **deployment name** of your GPT-4o model.
2. Copy `.env.example` to `.env` and fill in:
   ```
   AZURE_OPENAI_API_KEY=<your key>
   AZURE_OPENAI_ENDPOINT=https://<your-resource-name>.openai.azure.com/
   AZURE_OPENAI_DEPLOYMENT=<your GPT-4o deployment name>
   AZURE_OPENAI_API_VERSION=2024-10-21
   ```
   (Alternatively use `.streamlit/secrets.toml`; see `.streamlit/secrets.toml.example`.)
3. Run `streamlit run app.py` and click **Test connection** in the sidebar.

Use an API version your resource supports (check the Azure OpenAI documentation if 2024-10-21 is rejected).
`.env` and `secrets.toml` are in `.gitignore`; never commit keys or paste them into chat or code.

What GPT-4o does, and does not do:

| Feature | Where | Guard |
| --- | --- | --- |
| Rewrite the BR15 explanation in plain English | Lead detail, "GPT-4o rewrite" | Rejected if any record ID is dropped; original shown instead |
| Draft a customer message | Lead detail, "Draft customer message" | Draft only, never sent; permitted channel only; Do Not Contact blocked; rejected if it contains a price or internal ID |
| Review an explanation (LLM-as-a-judge) | Lead detail, "Review explanation" | Deterministic citation checks always run alongside |
| Check a customer draft before approval | Lead detail, "Check this draft" | A separate reviewing call, never a rewrite. Deterministic checks (price, internal IDs, promises of cover, names the machine, length, Do Not Contact) run whether or not a model is configured, and they are the ones that block |
| Ask the copilot | "Ask the copilot" tab | Read-only tools, dealer scope enforced in the tools, cannot approve or contact |
| Rules, scoring, routing, consent, approvals | Never | Deterministic code only |

Set `llm.polish_on_run: true` in `config.yaml` to have GPT-4o rewrite every lead explanation during
`run_pipeline.py` (slower and uses tokens). Set `llm.provider: none` to switch all AI features off.
