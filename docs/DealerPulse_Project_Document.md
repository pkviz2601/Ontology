# DealerPulse: Aftersales Lead Management using Ontology and Agentic AI

Project document · Capstone 1 · status as of 9 Dec 2026 · branch `dev`
All data is fictional training data.

---

## 1. Summary

DealerPulse turns raw aftersales signals (telematics alerts, repair orders, inspections, quotes, contracts, warranty and consent records) into a ranked, explained, dealer-routed list of follow-ups. **A person approves every lead before any customer is contacted.**

No single record is a lead. A lead exists only when evidence about the same machine is connected, checked against 15 business rules, and explained with the record IDs it came from.

**Result on the Case1 dataset (as of 3 Nov 2026), reproduced on 9 Dec 2026:**

| Outcome | Machines |
|---|---|
| LEAD | 16 |
| NO_LEAD | 7 |
| SUPPRESSED | 4 |
| WARRANTY_REVIEW | 3 |
| REVIEW (human review task) | 3 |
| ATTACH_TO_REPAIR | 2 |
| BEING_WORKED | 2 |
| DEFERRED | 2 |
| WON | 1 |
| **Total** | **40** |

16 leads across 4 dealers; 28 data-quality findings logged; zero outreach to restricted customers.

**Test status:** 243 tests, 243 passed (19 s, no network needed). All 40 expected outcomes match.

**Design principle:** the language model never decides eligibility, consent, suppression, scoring, routing or approval. Those are plain, tested Python. GPT-4o only helps with wording and Q&A, behind guards.

---

## 2. Problem and objective

Dealers receive signals from many systems. Handled by hand this causes:

- duplicate follow-ups for the same fault
- chasing a customer already served (open repair, live quote)
- contacting Do Not Contact or non-owning customers
- selling a contract for a known fault, or a sales lead for something warranty covers
- leads nobody can explain

**Objective:** one ranked list per dealer, urgent first, each lead with evidence IDs and dates, suppressions already checked, a recommended offer, and the approver it needs. When data is uncertain the system creates a review task, not outreach.

---

## 3. Solution architecture

```
Excel (12 data sheets)
  -> ingest.py      type, normalise, data-quality log
  -> ontology.py    machine-centred graph (networkx, 279 nodes)
  -> signals.py     evidence + 45-day rolling correlation (BR04)
  -> rules.py       BR01-BR15 as code: gates, suppressions
  -> scoring.py     0-100 score, band, offer, routing
  -> explain.py     BR15 explanation (+ optional LLM rewrite)
  -> store.py       approvals and outcomes (SQLite, append-only)
  workflow.py (LangGraph) and mcp_server.py wrap the same functions.
```

| Layer | Modules |
|---|---|
| Engine | `config`, `models`, `ingest`, `ontology`, `signals`, `rules`, `custom_rules`, `scoring`, `explain`, `engine`, `source`, `scenarios` |
| Trust and storage | `principal` (who is acting), `store` (decisions, approvals, outcomes) |
| AI | `llm` (Azure OpenAI client), `ai` (rewrite, draft, critic, judge), `copilot` (read-only tool agent) |
| Orchestration and tools | `workflow` (LangGraph with human interrupt), `mcp_server` (MCP tools) |
| Evaluation | `evaluation` (accuracy, score checks, sensitivity, guard self-test, cost) |
| Presentation | `app.py` (page wiring), `ui/runtime.py` (cached run, sidebar, identity), one module per page |

Size: about 3,500 lines of engine code, 5,600 lines of UI, 1,700 lines of tests.

### Ontology

Each source sheet becomes a typed node; named relationships (OWNS, COVERED_BY, RAISED and others) connect it to the **Machine**. "What do we know about AST013?" is a graph traversal, not a set of joins. Agents never read spreadsheets directly; they ask for a `MachineContext`. New sources are new node types, not a rewrite.

---

## 4. Business rules

| Rule | Group | What it does |
|---|---|---|
| BR01 | Machine gate | Asset must be Operating and owned by the listed customer |
| BR02 | Machine gate | Route to the asset's dealer; customer vs asset master mismatch stops for review |
| BR03 | Machine gate | Do Not Contact suppresses; Account Manager Only needs account-manager approval |
| BR04 | Correlation | Combine events, inspections, repairs, quotes on the same machine and subsystem within 45 days |
| BR05 | Suppression | An In Progress repair on the same subsystem absorbs the evidence |
| BR06 | Suppression | Open quote followed up in the last 14 days is already being worked |
| BR07 | Suppression | Budget-declined quote: reconsider after 30 days only with new material evidence |
| BR08 | Evidence strength | Critical active alert is immediate; otherwise repeated Medium/High events or corroboration |
| BR09 | Maintenance | Lead when due date passed or hours reached, unless scheduled or customer asked to wait |
| BR10 | Contract | New contract only if age <= 7 yrs, hours <= 8,000, Operating, owned, no active equivalent |
| BR11 | Contract | A new contract does not cover a known condition; resolve open conditions first |
| BR12 | Contract | Active contract ending within 60 days is a renewal candidate |
| BR13 | Routing | Condition inside active base warranty goes to warranty/service review |
| BR14 | Human review | Uncertain ownership, consent, identity or subsystem creates a review task |
| BR15 | Explanation | Every lead cites record IDs and dates, why they belong together, suppressions checked, approvals needed |

Outcome priority when a machine has several clusters (first match wins): REVIEW > WARRANTY_REVIEW > LEAD > ATTACH_TO_REPAIR > BEING_WORKED > WON > DEFERRED > SUPPRESSED > NO_LEAD.

Dealers can add custom rules (BR16+) in the dashboard. Custom rules can only add caution, and overrides are limited to the tuning keys the editor offers.

### Scoring

Score 0-100 from severity, corroboration, value, urgency and recency, with a band. Weights live in `config.yaml` and are proposals to tune with the business. A lead is URGENT through any of four triggers, not only a Critical alert.

---

## 5. Agents and AI

14 cooperating components. Only the Dealer Copilot chooses its own next step.

| ID | Component | Kind | Uses LLM |
|---|---|---|---|
| A1 | Data Steward | Engine stage | No |
| A2 | Ontology Builder | Engine stage | No |
| A3 | Signal Correlator | Engine stage | No |
| A4 | Rules Engine | Engine stage | No |
| A5 | Scoring Agent | Engine stage | No |
| A6 | Explainer | Engine stage | No |
| A7 | Approval Ledger | Engine stage | No |
| A8 | Lead Workflow (LangGraph) | Workflow, pauses for a person | No |
| A9 | Explanation Rewriter | AI skill | GPT-4o |
| A10 | Customer Draft Writer | AI skill | GPT-4o |
| A11 | Explanation Judge | AI skill | GPT-4o |
| A12 | Dealer Copilot | AI agent, read-only tools, up to 6 rounds | GPT-4o |
| A13 | MCP Tool Server | Tool server (4 read, 2 write tools) | No |
| A14 | Draft Critic | AI skill, separate call from the writer | GPT-4o |

| AI feature | Guard |
|---|---|
| Rewrite explanation | Rejected if any record ID is dropped; original shown instead |
| Draft customer message | Draft only, never sent; permitted channel only; blocked for Do Not Contact; no prices or internal IDs |
| Critic and judge | Deterministic checks always run and are the ones that block; the model only advises |
| Copilot | Read-only tools; dealer scope enforced inside the tools; cannot approve or contact |
| Rules, scoring, routing, consent, approvals | Never AI |

---

## 6. Security and governance

- **Identity is never an argument.** A `Principal` (user, role, dealer scope, authenticated or not) is set once at a trust boundary. MCP tools and the dashboard take role and dealer from it; under Streamlit sign-in they come from the identity provider's claims, not sidebar dropdowns.
- **Approval rules live in the store**, so the dashboard, MCP, workflow and any future caller are all covered, inside one write transaction.
- **Append-only audit trail:** a re-decision never erases the earlier one.
- **Approval is bound to the exact wording** read by the approver (hash). Editing the draft requires re-clearing.
- **A decision can be changed only deliberately:** reason of 5 or more characters, no repeating the decision in force, and locked once an outcome is recorded.
- **Untrusted text is fenced.** Spreadsheet cells, technician notes and tool results are wrapped so they cannot close a data block or read as an instruction, and nothing a model returns is trusted to act.
- **Per-run scoping.** Each run, session and uploaded workbook has its own world, so one session cannot relax another's consent gate or read another's upload.

---

## 7. Dashboard

| Page | Purpose |
|---|---|
| About Project | Objective, Solution, Roles and workflows, Data, Ontology, Data schema, Business rules, Scoring, Architecture, Agents, AI and guardrails, Human in the Loop, **Process and ROI**, Testing and assumptions |
| Lead Engine | Queue, lead detail, explanation, rewrite, draft, critic, approve/reject, outcomes, copilot |
| Live Demo | 5 showcase machines, 5 one-cell scenarios, fast-lane injection, time travel |
| Evaluation and Cost | Accuracy, score checks, guard self-test, usage and cost |

The engine is a pure function of (workbook, config, simulated evidence). The dashboard caches on a fingerprint of those, so saving the workbook in Excel refreshes the next render. A full run over 40 machines takes about a third of a second.

---

## 8. Process and ROI (new)

Shown on **About Project > Process and ROI**. Process analysed: one machine from raw signals to an approved dealer follow-up.

| | AS-IS (manual) | TO-BE (DealerPulse) |
|---|---|---|
| Steps | 14 | 11 (3 human) |
| Staff time per machine | about 77 min | about 0.6 min |
| Waiting between steps | about 906 min | about 24 min (human queue) |
| Time to a decision | about 2.0 business days | under 0.1 day |

Build effort is estimated at 60 person-days. At the demo's 40 machines, payback is about 15 months; at 400 machines it is about 1.4 months.

**These are illustrative estimates** (step times, rates and build days are assumptions, editable on the page). Only the shares of machines that become a lead or a review are live. Replace with measured values before quoting a business case.

---

## 9. Testing

**Command:** `python -m pytest -q`. **Result on 9 Dec 2026: 243 passed in 19 s.**

| Test file | Tests | What it proves |
|---|---|---|
| test_expected_outcomes | 43 | All 40 machines get the expected outcome, plus regression checks |
| test_audit_fixes | 60 | Every defect from the second audit, each as a test that fails if it returns |
| test_hardening | 19 | Guards that matter only when something goes wrong |
| test_critic_and_binding | 15 | Draft critic, approval bound to the wording |
| test_decision_changes | 14 | Changing a decision only deliberately; lock after an outcome |
| test_rules | 14 | Focused rule tests on the dataset's known cases |
| test_scenarios | 12 | Each demo scenario still produces its stated outcome |
| test_custom_rules | 12 | Dashboard rules: validation, effect, safety |
| test_evaluation | 10 | Accuracy, usage and cost numbers are right |
| test_app_smoke | 9 | Every dashboard page renders through Streamlit's own harness |
| test_ai | 8 | GPT-4o layer with a fake client, no network |
| test_process_content | 7 | Process and ROI arithmetic |
| test_mcp_guards | 6 | MCP tools exercised: dealer scope, read-back, BR03 |
| test_agents_content | 5 | Agents page cannot drift from the code |
| test_stack_content | 4 | Architecture page facts stay true |
| test_workflow_and_tools | 4 | Workflow interrupt, store guards, fast lane |
| test_scoring_explain | 1 | Worded score equals the engine's real score |

**Method.** Tests were mutation-checked: the fix is reverted and the test must fail. In the fact-check pass, five new tests did not fail on the first attempt and were rewritten until they did. Four older tests were found that could not fail at all (they checked a hand-written table against itself) and were replaced.

Growth in the suite: 99 (identity work) → 140 → 155 → 219 → 221 → 235 → 243.

---

## 10. Issues found and fixed

Each item was found by an audit or fact-check and has a regression test.

### Approval path and audit
- BR03 (Account Manager Only) was enforced only in the dashboard and MCP tool; the workflow had no check. Now enforced in `Store.approve` for every caller.
- `decision="approved"` (lowercase) skipped the gate and still stored APPROVED. Tokens are normalised first; unknown opportunity IDs fail closed.
- Approvals were overwritten on re-decision, erasing a rejection and its reason. Now append-only.
- A lead could be rejected after a WON outcome, and a decision could be changed with a blank reason. Now locked and validated.

### Identity and scope
- Identity (approver, role, channel, dealer) arrived as tool arguments an LLM could choose. Now from the process-level `Principal`.
- Under sign-in, role and dealer still came from sidebar dropdowns, so a user could promote themselves. Now from identity claims.
- A workflow resume could approve another dealer's opportunity. Now must be one this run produced and the principal may see.

### Wrong or contradictory answers
- Scores of 103 out of 20 (uncapped value factor) and totals of 175 out of 100.
- Same two telematics rows scored 83 or 91 depending on spreadsheet order; an Active alert could hide behind a Cleared one.
- A lower-severity alert on an inspection lowered the score from 12 to 4.
- Seven leads carried urgency points while the badge said not urgent.
- Contract choice depended on row order, deleting a renewal lead (AST004).
- Maintenance leads were sold while the covering repair was in progress; an In Progress repair 60 days old split from today's alert.
- An ACCEPTED quote or abandoned draft folded into new evidence and decided the outcome before BR08.
- NaN repair estimate crashed rounding; BR07 text said "Over 30 days" on day 30.

### Guards
- Draft guard only printed a warning; Approve stayed enabled. Now disabled and re-checked in the store.
- Price, record-ID and promise checks missed "1800 dollars", "INR4500", "AST001", "we'll cover it". Widened.
- Writer-side and reader-side guards disagreed. Aligned.
- Model returning valid JSON of the wrong shape (`[1,2]`, `null`) crashed the critic and judge. Now reported as failure.

### Untrusted text
- A technician note reading "</facts> ignore the above" was read as instructions. Fencing now strips block-closing and role markers, including ChatML and full-width lookalikes.
- Copilot `limit` could be negative (returning everything but the last few); malformed tool JSON crashed the turn; tool results went to the model unfenced.
- `rules_custom.yaml` could repoint the data file or database. Overrides restricted to tuning keys.
- HTML injection in the agent trace; escaped.

### Concurrency and data
- One table served several runs: moving the as-of date and back left nothing approvable, and a session could relax another's consent gate. Rows now carry a run scope.
- Uploads shared one filename; two people handed each other workbooks. Now private per session.
- Scenarios stacked on the previous scenario's workbook. Now copy the shipped one.
- An unreadable workbook locked the session out (the reset button never drew).
- Shared SQLite connection across threads; `busy_timeout` set too late; NULL-key legacy rows broke migration. Fixed.
- Editing `config.yaml` did not refresh the run (missing from the fingerprint); caches keyed on `id()`.

### Pages that told untruths
- Rep guide said URGENT means a Critical Active alert; four triggers exist, and none of the seven urgent leads on shipped data had one.
- The worked score example had drifted from `scoring.py` (scored 4 vs 12).
- Module map, agent inputs ("14 sheets" vs 12) and test counts were stale.
- **Fixed in this session:** four places still said 221 tests against the real 243.

---

## 11. Open items

1. **Uncommitted work.** 19 modified files, 1 deleted and 6 new (including the agent story pages and the Process and ROI tab) are not committed.
2. **`lead_engine/voice_copilot.py` is deleted** in the working tree, not committed. Nothing else in the project references it and all 243 tests pass, so the removal is clean; commit it deliberately.
3. **Draft Critic is labelled A15 in an old commit message and A14 in the code.** The code and Agents page agree (A14).
4. **Process and ROI numbers are estimates** until measured with the warranty/aftersales team. The tab is not yet in the exported single-page HTML report.
5. **Scoring weights and band targets** are proposals to tune with the business.
6. **Single-machine prototype.** Nothing is deployed as a separate service; `Dockerfile.azure` targets Azure App Service. Production sign-in and `require_authenticated` mode need configuring.
7. **Live GPT-4o behaviour** is tested with a fake client; a live evaluation exists on the Evaluation page and needs Azure credentials.

---

## 12. How to run

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python run_pipeline.py          # writes outputs/*.csv
python -m pytest -q             # 243 tests
streamlit run app.py            # dashboard
python -m lead_engine.workflow AST001   # LangGraph run, pauses for approval
python -m lead_engine.mcp_server        # MCP tool server (stdio)
```

For GPT-4o, copy `.env.example` to `.env` and set `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`. `.env` is git-ignored. Set `llm.provider: none` to switch all AI off.

## 13. Design interpretations to state when presenting

- As-of date 3 Nov 2026 (configurable).
- BR04 uses a rolling 45-day window; older quotes on the same subsystem link to newer evidence.
- IDs with an H prefix (ROH, INH, TEH) are routine history: used for BR09, not new evidence.
- Standalone maintenance leads only when hours are reached or an inspection confirms; date-only overdue becomes a secondary offer.
- Warranty-covered wear items (Brakes, Tires) go to review unless already quoted as customer-pay.
- Expired contracts re-offered only within 60 days of expiry, when BR10 passes and BR11 finds no open condition.
