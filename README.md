# Aftersales Lead Engine

Capstone 1 - Aftersales Lead Management using Ontology and Agentic AI.

An ontology-led, human-approved lead engine. It connects every aftersales signal to the
machine it concerns, applies the 15 business rules as code, and gives each dealer a ranked,
explained list of follow-ups that a person approves before any customer is contacted.

On the Case1 trainee dataset (as of 3 Nov 2026) it produces **16 leads** across 4 dealers,
3 warranty reviews, 3 review tasks, and correctly does not pursue 18 machines, with zero
outreach to restricted customers.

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
| `python -m pytest -q` | 219 tests: all 40 expected outcomes, every rule, scores, workflow, guards, evaluation, the GPT-4o layer (fake client), every demo scenario, and every dashboard page rendered through Streamlit's own harness |
| `streamlit run app.py` | Dealer dashboard: queue, explanations, GPT-4o rewrite/draft/critic/review, copilot chat, approve/reject, outcomes, and a Live Demo page |
| `python -m lead_engine.workflow AST001` | LangGraph run for one machine: pauses for human approval, then resumes |
| `python -m lead_engine.voice_copilot DLR01` | Dealer copilot (text mode; plug in speech-to-text and text-to-speech) |
| `python -m lead_engine.mcp_server` | MCP tool server (stdio) shared by workflow, UI and voice |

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
  voice_copilot.py          dealer voice copilot (extension)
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
