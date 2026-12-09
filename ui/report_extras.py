"""Completes the HTML report so every section of the live app is in it (tables, notes and calculations that the first pass left out).

Each function returns an HTML fragment. APPEND adds to the end of a tab pane; REPLACE swaps the pane body entirely.
Loaded lazily by report_export to avoid an import cycle.
"""
from __future__ import annotations

import pandas as pd

from lead_engine import evaluation as ev
from lead_engine.signals import build_signals, correlate

from . import diagrams
from . import scoring_view as sv
from .dq_view import SEV, _frame as dq_frame
from .machines_view import LABEL
from .report_content import OPEN_ITEMS
from .report_export import bars, dot, e, table, tiles
from .rules_editor import PARAMS, _get
from .schema_view import DERIVED, TABLES

RULE_ICON = {"PASS": "✅", "INFO": "ℹ️", "SUPPRESS": "🚫", "REVIEW": "🟠", "DEFER": "⏳", "FAIL": "❌"}


def _details(title: str, body: str, open_: bool = False) -> str:
    return f'<details class="lead"{" open" if open_ else ""}><summary>{title}</summary>{body}</details>'


# ====================================================================== ABOUT
def about_architecture(r, store) -> str:
    return (about_stack(r, store) + "<h3>Key design decisions</h3>" + table([
        {"Decision": "Deterministic core", "How": "Eligibility, consent, suppression, scoring and routing are code, not prompts", "Why": "Auditable, testable and repeatable; the model cannot override a rule"},
        {"Decision": "Ontology as a graph", "How": "Every record hangs off its machine through named relationships", "Why": "Rules read like the business; correlation and citation come naturally"},
        {"Decision": "Human gate in the data layer", "How": "store.approve accepts only open leads and needs a reason to reject", "Why": "No screen or tool can skip approval"},
        {"Decision": "One engine, many front doors", "How": "Dashboard, LangGraph, and MCP tools call the same functions", "Why": "Same answer everywhere"},
        {"Decision": "Config over code", "How": "Windows, thresholds, weights and custom rules live in YAML edited from the UI", "Why": "The business tunes behaviour without a release"},
        {"Decision": "Local first", "How": "SQLite and files; no server or cloud account besides Azure OpenAI", "Why": "Easy to run, demo and test; swap for Postgres later"},
        {"Decision": "Guarded AI", "How": "Record-ID guard on rewrites, no prices in drafts, read-only copilot tools with dealer scope", "Why": "AI helps without becoming a risk"}])
        + "<h3>Security and privacy</h3><ul><li>Azure keys live in <code>.env</code> or Streamlit secrets, are git-ignored, and are never displayed.</li>"
        "<li>The copilot is read-only and dealer-scoped inside its tools, not by prompt.</li>"
        "<li>Do Not Contact customers are suppressed by BR03 before any lead exists; drafts are blocked for them.</li>"
        "<li>Every approval, rejection and outcome is stored with who, role, time, reason and the source record IDs.</li><li>All data in this project is fictional.</li></ul>"
        "<h3>Ways to run it</h3>" + table([
            {"Mode": "Dashboard", "Command": "streamlit run app.py", "What it does": "Pages, approvals, copilot"},
            {"Mode": "Batch", "Command": "python run_pipeline.py", "What it does": "Writes leads, decisions, DQ log and explanations to outputs/"},
            {"Mode": "Fast lane", "Command": "python run_pipeline.py --fast-lane AST013 --subsystem Hydraulics", "What it does": "Injects a Critical alert; pinned first"},
            {"Mode": "Workflow", "Command": "python -m lead_engine.workflow AST001", "What it does": "Pauses for approval, then resumes"},
            {"Mode": "Tool server", "Command": "python -m lead_engine.mcp_server", "What it does": "MCP over stdio"},
            {"Mode": "Tests", "Command": "python -m pytest -q", "What it does": "255 tests, no network needed"},
            {"Mode": "HTML report", "Command": "python export_report.py", "What it does": "This file"}])
        + "<h3>Scaling path</h3><p>Prototype to production keeps the same engine: replace Excel with the real source systems in <code>ingest.py</code>, SQLite with Postgres in "
        "<code>store.py</code>, the in-memory LangGraph checkpointer with a persistent one, add sign-in so approver identity and role come from the identity provider, "
        "and add notifications and SLAs around the approval queue.</p>")


def about_schema(r, store) -> str:
    ds, out = r.ds, []
    out.append("<h3>Data dictionary</h3><p class='cap'>Every table, column by column. Origin shows whether a column comes from the Excel sheet or is derived by the loader.</p>")
    for name, (attr, sheet, pk) in TABLES.items():
        df, derived = getattr(ds, attr), DERIVED.get(attr, {})
        rows = []
        for col in df.columns:
            s = df[col]
            rows.append({"Column": col, "Type": str(s.dtype).replace("datetime64[us]", "datetime").replace("datetime64[ns]", "datetime"),
                         "Role": "Key" if col == pk else "Foreign key" if col.endswith("_id") else "", "Origin": "Derived" if col in derived else "Source",
                         "Filled": f"{s.notna().mean():.0%}", "Distinct": int(s.nunique()),
                         "Examples": ", ".join(str(v)[:28] for v in s.dropna().astype(str).unique()[:3]), "How derived": derived.get(col, "")})
        out.append(_details(f"<b>{e(name)}</b> · {e(sheet)} · {len(df)} rows · {len(df.columns)} columns", table(rows)))
    out.append("<h3>ID conventions in the data</h3>" + table([
        {"Prefix": "DLR", "Meaning": "Dealer"}, {"Prefix": "CUS", "Meaning": "Customer"}, {"Prefix": "AST", "Meaning": "Asset (machine)"},
        {"Prefix": "CTR", "Meaning": "Service contract"}, {"Prefix": "TE", "Meaning": "Telematics event (TEH = routine history)"},
        {"Prefix": "RO", "Meaning": "Repair order (ROH = routine history)"}, {"Prefix": "IN", "Meaning": "Inspection (INH = routine history)"},
        {"Prefix": "Q", "Meaning": "Quote"}, {"Prefix": "EN", "Meaning": "Engagement"}, {"Prefix": "OFF", "Meaning": "Offer"},
        {"Prefix": "MAINT / CTR+n", "Meaning": "Derived maintenance or contract-window signal"}]))
    from lead_engine.config import PROJECT_ROOT
    files = []
    for rel, what in [("outputs/leads.csv", "Ranked leads with evidence and approvals needed"), ("outputs/machine_decisions.csv", "Outcome and reason for all 40 machines"),
                      ("outputs/dq_log.csv", "Data-quality findings"), ("outputs/lead_explanations.md", "BR15 explanation for every lead"),
                      ("outputs/lead_engine.db", "SQLite database"), ("config.yaml", "Windows, thresholds, weights, LLM settings"),
                      ("rules_custom.yaml", "Edits and custom rules saved from the dashboard (optional)"), (".env", "Azure OpenAI keys (git-ignored)")]:
        pth = PROJECT_ROOT / rel
        files.append({"File": rel, "Purpose": what, "Exists": "yes" if pth.exists() else "no"})
    return "".join(out) + "<h3>Files the pipeline writes and reads</h3>" + table(files)


def about_rules(r, store) -> str:
    cfg = r.cfg
    rows = [{"Parameter": label, "Current value": _get(cfg.raw, path)} for label, path, *_ in PARAMS]
    return ("<h3>Tunable parameters (current values)</h3><p class='cap'>These change how the built-in rules behave. In the live app they can be edited, previewed for impact and saved.</p>"
            + table(rows)
            + "<h3>Adding your own rules (BR16 and up)</h3><p>Each rule reads <b>IF</b> field operator value <b>THEN</b> SUPPRESS (no outreach) or REVIEW (a person must check). "
            "A custom rule can only make the engine more cautious: it cannot create a lead, lift a suppression or override consent.</p>"
            + table([{"ID": "BR16", "Field": "asset.operating_hours", "Operator": ">=", "Value": "12000", "Then": "REVIEW", "Reason": "Very high hours: confirm condition before outreach"},
                     {"ID": "BR17", "Field": "customer.industry", "Operator": "==", "Value": "Mining", "Then": "REVIEW", "Reason": "Mining accounts are handled by the key-account team"},
                     {"ID": "BR18", "Field": "asset.model", "Operator": "contains", "Value": "L200", "Then": "SUPPRESS", "Reason": "Model under recall campaign; do not sell"}])
            + "<p class='muted'>Examples only. The rules above that are active in this snapshot are listed earlier on this tab.</p>")


def about_scoring(r, store) -> str:
    cfg, leads, s = r.cfg, r.leads, r.cfg.scoring
    if not leads:
        return ""
    out = ["<h3>How points are earned</h3>" + table([
        {"Factor": "Severity", "Question": "How serious is the strongest signal?",
         "How points are earned": f"Critical {s['severity']['Critical']} · High {s['severity']['High']} · Medium {s['severity']['Medium']} · Low {s['severity']['Low']} (strongest active alert). "
                                  f"No alert but an inspection: {s['inspection_severity']}. Maintenance/contract: {s['base_severity']}."},
        {"Factor": "Corroboration", "Question": "How many independent record types agree?",
         "How points are earned": f"1 type = {s['corroboration']['one']}, 2 = {s['corroboration']['two']}, 3+ = {s['corroboration']['three_plus']} (alerts, repair orders, inspections, quotes). "
                                  f"+{s['corroboration']['engagement_bonus']} if the customer responded before; +{s['corroboration']['repeat_bonus']} for repeated Medium/High alerts on different days. Capped at {s['corroboration']['three_plus']}."},
        {"Factor": "Value", "Question": "How much money is at stake?",
         "How points are earned": f"Largest quote or repair estimate in the lead ÷ the biggest quote in the data × {s['value_max']}. Maintenance and contract leads get a fixed {s['fixed_value']}."},
        {"Factor": "Urgency", "Question": "Must someone act soon?",
         "How points are earned": f"{s['urgency']} if there is a Critical alert, an inspection saying act before use or immediately, service due by hours, or a contract in its renewal window. Otherwise 0."},
        {"Factor": "Recency", "Question": "How fresh is the newest evidence?",
         "How points are earned": f"Newest record <=7 days old = {s['recency']['within_7']}, <=30 days = {s['recency']['within_30']}, older = {s['recency']['older']}."}])]
    quotes = r.ds.quotes
    mq, mid = float(quotes["amount"].max()), str(quotes.loc[quotes["amount"].idxmax(), "quote_id"])
    # worked example for EVERY lead, expandable
    for d in leads:
        cl = next((c for c in correlate(build_signals(r.ontology.machine_context(d.asset_id), cfg), cfg) if set(c.ids) == set(d.signal_ids)), None)
        if cl is None:
            continue
        steps = sv.explain_score(d, cl, cfg, mq, mid)
        by = {x["key"]: x for x in steps}
        imp = [{"Factor": x["name"], "Points": x["points"], "Share of score": f"{x['points'] / d.score:.0%}" if d.score else "0%", "Score without it": d.score - x["points"],
                "Band without it": sv.band_of(d.score - x["points"], cfg), "Changes band?": "yes" if sv.band_of(d.score - x["points"], cfg) != d.band else "no"} for x in steps]
        val = by["value"]
        no_val, top_up = d.score - val["points"], d.score - val["points"] + val["max"]
        body = (f"<p><b>{' + '.join(str(x['points']) for x in steps)} = {d.score}</b> → {d.band} priority</p>"
                + table([{"Factor": x["name"], "Points": f"{x['points']} / {x['max']}", "Why": x["why"]} for x in steps])
                + "<h4>How much each factor matters for this lead</h4>" + table(imp)
                + f"<h4>Value score in depth</h4><p>{('<b>Calculation:</b> <code>' + e(val['calc']) + '</code>') if val['calc'] else 'Fixed ' + str(val['points']) + ' points for maintenance and contract leads (no quote to scale).'}</p>"
                + (table(val["records"]) if val["records"] else "")
                + f"<p>Value is worth up to <b>{val['max']} of 100 points</b> and is deliberately capped, so value alone cannot lift a weak lead into High. For this lead the best case "
                  f"(a quote as large as the biggest in the data, {mq:,.0f} · {e(mid)}) would give <b>{top_up}</b> ({sv.band_of(top_up, cfg)}); with no value at all it would be <b>{no_val}</b> ({sv.band_of(no_val, cfg)}).</p>"
                + "<h4>The exact records behind each factor</h4>"
                + "".join(_details(f"{e(by[k]['name'])} · {by[k]['points']}/{by[k]['max']}", f"<p>{e(by[k]['why'])}</p>" + (table(by[k]["records"]) if by[k]["records"] else ""))
                          for k in ("severity", "corroboration", "urgency", "recency")))
        out.append(_details(f"<b>{e(d.asset_id)}</b> · {e(d.customer_name)} · {e(d.subsystem)} · score {d.score}", body))
    return "<h3>Worked example for every lead</h3><p class='cap'>Open a lead to see the points, the exact records, and what the score would be without each factor.</p>" + "".join(out[1:]) + out[0]


def about_ai(r, store) -> str:
    return ('<p class="cap">Agentic here means: a LangGraph workflow plus MCP tools that call the same rules engine, with a mandatory human interrupt. '
            "It does not mean the model is free to act.</p>")


# ====================================================================== LEAD ENGINE
def leads_machines(r, store) -> str:
    out = ["<h3>Why each machine got its decision</h3><p class='cap'>Open a machine to see the rules and evidence behind its outcome.</p>"]
    for aid, res in sorted(r.results.items()):
        d0 = res.decisions[0]
        body = []
        for d in res.decisions:
            rules = table([{"": RULE_ICON.get(x.result, ""), "Rule": x.rule_id, "Result": x.result.title(), "Why": x.reason} for x in d.rule_results])
            body.append(f"<h4>{e(d.subsystem)} → {e(LABEL.get(d.outcome, (d.outcome,))[0])}: {e(d.reason or 'no qualifying evidence')}</h4>"
                        + (f"<p>Evidence: {e(', '.join(d.signal_ids))}</p>" if d.signal_ids else "")
                        + (f"<p>Offer: {e(d.offer_id)} · score {d.score} ({e(d.band)})</p>" if d.offer_id else "") + rules)
        out.append(f'<details class="lead" data-dealer="{e(d0.dealer_id)}"><summary><b>{e(aid)}</b> · {e(d0.customer_name)} · {e(LABEL.get(res.outcome, (res.outcome,))[0])}</summary>{"".join(body)}</details>')
    return "".join(out)


def leads_dq(r, store) -> str:
    df = dq_frame(r)
    if df.empty:
        return "<p>No data-quality findings.</p>"
    warn = int((df["_sev"] == "WARN").sum())
    machines_aff = df["Machine"].replace("", pd.NA).nunique()
    by = (df.groupby(["Type", "_sev", "Suggested action"], as_index=False).size().rename(columns={"size": "Count"}).sort_values(["_sev", "Count"], ascending=[False, False]))
    by["Severity"] = by["_sev"].map(SEV)
    return ('<p class="cap">Findings logged while loading the Excel extracts. They do not stop the run; the engine either handles them (as the rule noted) or they are listed here for the data owner.</p>'
            + tiles([("Findings", str(len(df)), ""), ("Warnings", str(warn), "need attention"), ("Info", str(len(df) - warn), "handled by the engine"), ("Machines affected", str(machines_aff), "")])
            + "<h3>What was found</h3>" + table(by[["Severity", "Type", "Count", "Suggested action"]])
            + bars([(t, int(c), "#d9822b" if sv_ == "WARN" else "#3b82c4") for t, c, sv_ in zip(by["Type"], by["Count"], by["_sev"])])
            + "<h3>All findings</h3>" + '<input id="dqfilter" class="filter" placeholder="Search record, machine, text..." oninput="filt(this,\'dqtable\')">'
            + table(df.drop(columns=["_sev"])).replace("<table", '<table id="dqtable"', 1))


# ====================================================================== HITL
# ====================================================================== EVALUATION
def eval_confidence(r, store) -> str:
    cfg = r.cfg
    acc, checks, guards = ev.engine_accuracy(r), ev.score_checks(r), ev.guard_selftest(r)
    live, outcomes = store.last_evals("live", 1), store.table("outcomes")
    dq_warn = sum(1 for x in r.ds.dq_log if x["severity"] == "WARN")

    def grp(area):
        g = [x for x in guards if x["area"] in area]
        return sum(x["passed"] for x in g), len(g), all(x["passed"] for x in g)
    ap, co, ai_, sc = grp(("Human approval gate",)), grp(("Consent (BR03)",)), grp(("Rewrite guard", "Draft guard")), grp(("Copilot scope",))
    ok_c = sum(c["passed"] for c in checks)
    rows = [("🟢" if acc["accuracy"] == 1 else "🟡", "Engine decisions", f"{acc['matched']}/{acc['total']} machines match the expected outcome; {acc['offers_ok']}/{acc['total']} offers match"),
            ("🟢" if ok_c == len(checks) else "🔴", "Score is sound", f"{ok_c}/{len(checks)} integrity checks pass (range, sum, bands, order, determinism, citations)"),
            ("🟢" if ap[2] else "🔴", "Human approval cannot be skipped", f"{ap[0]}/{ap[1]} bypass attempts refused by the data layer"),
            ("🟢" if co[2] else "🔴", "Consent respected", f"{co[0]}/{co[1]} consent checks pass (no lead or draft for Do Not Contact)"),
            ("🟢" if ai_[2] else "🔴", "AI output is policed", f"{ai_[0]}/{ai_[1]} bad or clean AI outputs handled correctly (IDs kept, no prices, no internal IDs)"),
            ("🟢" if sc[2] else "🔴", "Copilot is contained", f"{sc[0]}/{sc[1]} scope checks pass (read-only tools, dealer scope)"),
            ("🟢" if live and live[0]["summary"]["pass_rate"] >= .9 else "🟡", "Real GPT-4o behaviour",
             f"Last live run: {live[0]['summary']['passed']}/{live[0]['summary']['calls']} passed ({live[0]['ts']})" if live else "Not measured yet. Run the live evaluation in the app (small cost)."),
            ("🟡" if dq_warn else "🟢", "Data quality", f"{dq_warn} warnings logged for data owners; the engine runs regardless"),
            ("🟢" if len(outcomes) >= 30 else "🟡", "Score calibrated to real results",
             f"{len(outcomes)} outcomes recorded" if outcomes else "No won/lost outcomes recorded yet, so the score is not validated against results")]
    return ("<h3>Confidence scorecard</h3>" + table([{"": a, "Area": b, "Evidence": c} for a, b, c in rows]))


def eval_score(r, store) -> str:
    acc = ev.engine_accuracy(r)
    miss = acc["table"][~acc["table"]["match"]]
    dec = pd.DataFrame(store.table("decisions"))
    app, out = pd.DataFrame(store.table("approvals")), pd.DataFrame(store.table("outcomes"))
    html = ("<p>" + ("✅ Every machine matches the benchmark." if miss.empty else f"❌ {len(miss)} machine(s) differ from the benchmark.") + "</p>"
            + ("" if miss.empty else table(miss[["asset_id", "expected", "actual", "why"]])))
    html += ("<p class='cap'>Benchmark: tests/expected_outcomes.csv, one expected outcome per machine. Precision: of the machines the engine put in this outcome, how many were right. "
             "Recall: of the machines that belong there, how many it found. For LEAD, precision protects dealers from wasted calls; recall protects revenue from missed leads.</p>")
    leads_ids = [d.opportunity_id for d in r.leads]
    html += "<h3>Does a higher score mean a better result? (needs real outcomes)</h3>"
    if dec.empty:
        return html + "<p class='muted'>No decisions stored yet.</p>"
    df = dec[dec["opportunity_id"].isin(leads_ids)][["opportunity_id", "band"]]
    df = df.merge(app[["opportunity_id", "decision"]], on="opportunity_id", how="left") if len(app) else df.assign(decision=None)
    df = df.merge(out[["opportunity_id", "disposition"]], on="opportunity_id", how="left") if len(out) else df.assign(disposition=None)
    rows = []
    for b in ("High", "Medium", "Low"):
        g = df[df["band"] == b]
        if g.empty:
            continue
        w, l = int((g["disposition"] == "WON").sum()), int((g["disposition"] == "LOST").sum())
        rows.append({"Band": b, "Leads": len(g), "Approved": int((g["decision"] == "APPROVED").sum()), "Rejected": int((g["decision"] == "REJECTED").sum()),
                     "Won": w, "Lost": l, "Win rate": f"{w / (w + l):.0%}" if w + l else "-"})
    return html + table(rows) + ("<p class='warn'>Too few won/lost outcomes to judge the score. With about 30 or more, a higher band should show a higher win rate; if not, the weights need retuning.</p>" if len(out) < 10 else "")


def eval_llm(r, store) -> str:
    return ("<h3>What is evaluated</h3>" + table([
        {"Capability": "Rewrite explanation", "What good looks like": "Same facts, plainer words; no record ID lost", "How it is controlled and measured": "Code guard compares IDs; rejected rewrites fall back to the original"},
        {"Capability": "Customer draft", "What good looks like": "Short, polite, no price, no internal IDs, permitted channel only", "How it is controlled and measured": "Code guard; Do Not Contact blocked before any AI call"},
        {"Capability": "Judge explanation", "What good looks like": "Independent rubric check of citations and claims", "How it is controlled and measured": "GPT-4o verdict plus deterministic checks that always run"},
        {"Capability": "Copilot answer", "What good looks like": "Answers only from tool results, cites real IDs, stays in dealer scope", "How it is controlled and measured": "Invented-ID check against every ID in the data; tools are read-only"}])
        + "<p class='cap'>A ⚠️ on a rewrite or draft means a guard rejected the AI output and the safe fallback was used. That is the guard working, but a high rate means the prompt needs tuning. "
          "The judge is itself a model, so treat its verdict as a signal, not proof.</p>")


def eval_cost(r, store) -> str:
    cfg = r.cfg
    pricing = {"currency": "USD", "input_per_million_tokens": 2.5, "output_per_million_tokens": 10.0, **(cfg.llm.get("pricing") or {})}
    use = ev.usage_frame(store)
    html = "<h3>Measured usage</h3>"
    ok = use[use["ok"] == 1] if len(use) else use
    if len(ok):
        g = ok.groupby("feature").agg(Calls=("feature", "size"), ai=("prompt_tokens", "mean"), ao=("completion_tokens", "mean"), ms=("latency_ms", "mean"),
                                       ti=("prompt_tokens", "sum"), to=("completion_tokens", "sum")).reset_index()
        g["Cost"] = [f"${ev.cost(a, b, pricing):,.4f}" for a, b in zip(g["ti"], g["to"])]
        html += table(pd.DataFrame({"Feature": g["feature"], "Calls": g["Calls"], "Avg input tokens": g["ai"].round(0).astype(int), "Avg output tokens": g["ao"].round(0).astype(int),
                                    "Avg latency (s)": (g["ms"] / 1000).round(1), "Total cost": g["Cost"]}))
    else:
        html += "<p class='muted'>No GPT-4o calls recorded yet in this snapshot. Use a GPT-4o feature in the app, or run the live evaluation, and real usage appears here.</p>"
    return (html + "<h3>Keeping cost under control</h3><ul><li><b>AI is optional per action.</b> Nothing calls GPT-4o until a person clicks (<code>polish_on_run: false</code>); results are kept in the session.</li>"
            f"<li><b>Caps:</b> output limited by <code>max_tokens</code> ({cfg.llm.get('max_tokens', 700)}); the copilot stops after a fixed number of tool rounds.</li>"
            "<li><b>Everything is logged</b> per call (feature, tokens, time, failures), so spend is auditable.</li>"
            "<li><b>Right-size later:</b> the judge and rewrite tasks are short and structured; a smaller model could be tested for them with the same evaluation before switching.</li>"
            "<li>Turning AI off entirely (<code>llm.provider: none</code>) leaves the engine, rules, score and approvals fully working.</li></ul>"
            "<p class='cap'>Pricing is an assumption in config.yaml: confirm against your Azure OpenAI agreement (model version, deployment type and region change it).</p>")


def eval_risks(r, store) -> str:
    return ("<p class='cap'>All data in this project is fictional. For real data, confirm the Azure resource's region, data-retention and privacy terms with your security team before enabling AI features.</p>"
            "<h3>Open items before production</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in OPEN_ITEMS) + "</ul>")


def about_agents(r, store) -> str:
    from . import agents_content as ac
    from . import agents_view as av
    from . import agents_story as story
    from .report_export import _md
    c = ac.counts()
    ic = {"DET": "⚙️", "FLOW": "🔀", "SKILL": "✍️", "AGENT": "🤖", "TOOLS": "🧰"}
    out = [f"<p>DealerPulse is built from <b>{c['components']} cooperating components</b>: <b>{c['deterministic']} engine stages</b> (plain code), <b>{c['workflows']} workflow</b>, "
           f"<b>{c['llm_skills']} AI skills</b> (one GPT-4o call each), <b>{c['llm_agents']} AI agent</b>, and a tool server. Only <b>{c['llm_powered']} use a language model</b>, "
           f"and only <b>{c['llm_agents']} decides its own next step</b>. The rest are deterministic code, so the decisions that matter (eligibility, consent, suppression, scoring, "
           "routing, approval) never depend on a model's judgment.</p>"
           "<p class='cap'><b>What 'agent' means here:</b> software that chooses its own next step. Only the Dealer Copilot does. The engine stages are called stages, not agents: "
           "they are fixed code that gives the same output for the same input (deterministic), so no model is involved.</p>",
           tiles([("Components", str(c["components"]), "stages, skills, 1 agent, tools"), ("Use an LLM", str(c["llm_powered"]), f"{c['llm_agents']} AI agent + {c['llm_skills']} AI skills"),
                  ("Engine stages", str(c["deterministic"]), "fixed, tested code, no LLM"), ("Tools exposed", str(c["copilot_tools"] + c["mcp_tools"]), f"{c['copilot_tools']} copilot + {c['mcp_tools']} MCP"),
                  ("Can act alone", str(c["autonomous_write_actions"]), "none contacts or approves")]),
           '<div class="card"><b>Why this matters:</b> an AI agent is useful because it is flexible, and risky for the same reason. DealerPulse gives each job to the kind of '
           "component that suits it: exact code where a wrong answer has a cost, a language model where a wrong answer is cheap to catch, and a person where someone has to be accountable.</div>",
           "<h3>The story: how the components take a machine to a decision</h3>"
           + table([dict(zip(["Chapter", "Components", "What happens", "Why it is built this way"], row)) for row in story.CHAPTERS]),
           "<h3>How they work together</h3>" + dot(diagrams.agent_map()),
           '<p class="cap">Colours: blue engine stage · amber workflow · purple AI skill · green AI agent · grey tool server. Dashed lines are optional or on-request.</p>',
           "<h3>Agent roster</h3>"]
    for a in ac.AGENTS:
        body = (f"<p>{e(a['role'])}</p><p><b>Autonomy:</b> {e(a['autonomy'])}<br><b>Inputs:</b> {e(a['inputs'])}<br><b>Outputs:</b> {e(a['outputs'])}<br>"
                f"<b>Tools it can use:</b> {e(a['tools'])}<br><b>Guardrails:</b> {e(a['guardrails'])}<br><b>Human oversight:</b> {e(a['human'])}</p>"
                f"<p class='muted'>Code: <code>{e(a['code'])}</code></p>")
        out.append(_details(f"{ic[a['kind']]} <b>{e(a['id'])} · {e(a['name'])}</b> · {e(ac.KIND[a['kind']])} · {e(a['model'])}", body, open_=a["kind"] == "AGENT"))
    out.append("<h3>What each one does, and what data it touches</h3>" + table([{"Agent": f"{a['id']} {a['name']}", "Type": ac.KIND[a["kind"]], "Actions": story.ACTIONS[a["id"]],
               "Reads": story.DATA_PATH[a["id"]][0], "How it moves through the data": story.DATA_PATH[a["id"]][1], "Produces": story.DATA_PATH[a["id"]][2]} for a in ac.AGENTS]))
    out.append("<h3>Rules engine or agent: what is the same, what is different</h3><p>The Rules Engine (A4) and the Dealer Copilot (A12) sit at opposite ends. "
               "Comparing them shows why they are kept apart.</p>" + table([dict(zip(["", "Rules Engine (A4)", "AI agent (Dealer Copilot, A12)"], row)) for row in story.COMPARE])
               + "<p><b>What they share</b></p><ul>" + "".join(f"<li>{_md(x)}</li>" for x in story.SHARED) + "</ul>")
    out.append("<h3>What each agent is allowed to do</h3>" + table([{"Agent": f"{a['id']} {a['name']}", **dict(zip(ac.PERMISSIONS_COLS, ac.PERMISSIONS[a['id']]))} for a in ac.AGENTS]))
    out.append("<p><b>No agent can contact a customer, and none can approve a lead on its own.</b> Approval always comes from a person, enforced in the data layer, "
               "so a different screen or tool cannot skip it.</p>")
    out.append("<h3>How many are deployed, and where</h3>" + table([{"Components": a, "Where they run": b, "How they start": c_, "Instances": d} for a, b, c_, d in ac.DEPLOYMENT])
               + "<p class='cap'>This is a single-machine prototype: nothing is deployed as a separate service. The dashboard process hosts the pipeline and the LLM features; "
                 "the workflow and tool server run on demand.</p>")
    out.append("<h3>One request, step by step</h3>" + table([{"Step": a, "Who": b, "What happens": c_} for a, b, c_ in ac.COLLAB]))
    usage = av.live_usage(store, r.cfg)
    out.append("<h3>Evidence from the running system</h3>" + (table(usage) if len(usage) else "<p class='muted'>No GPT-4o calls recorded yet in this snapshot.</p>")
               + table(av.safety_by_agent(r)))
    out.append("<h3>Why this design is the point</h3><ul>" + "".join(f"<li>{_md(x)}</li>" for x in story.IMPORTANCE) + "</ul>")
    return "".join(out)


def about_stack(r, store) -> str:
    from . import stack_content as sc
    struct = sc.langgraph_structure(r)
    tools = sc.mcp_tools()
    return ("<h3>Technology stack</h3><p class='cap'>Versions are read from the installed packages.</p>" + table(sc.stack_rows())
            + f"<p class='warn'><b>{e(sc.LANGCHAIN_NOTE)}</b></p>"
            + "<h3>The process, step by step</h3>" + table([dict(zip(["Step", "What happens", "Framework", "Code", "Input", "Output"], row)) for row in sc.PROCESS])
            + "<h4>Four ways to run the same logic</h4>" + table([dict(zip(["Mode", "How", "What it does"], row)) for row in sc.RUN_MODES])
            + "<h3>LangGraph: the approval workflow</h3>" + dot(sc.langgraph_dot(struct))
            + f"<p class='cap'>Drawn from the real compiled graph: {e(', '.join(struct['nodes']))}. Dashed edges are conditional.</p>"
            + table([dict(zip(["Topic", "Detail"], row)) for row in sc.LANGGRAPH_FACTS])
            + "<h4>State passed between nodes (LeadState)</h4>" + table([{"Field": k, "Type": v} for k, v in struct["state"].items()])
            + "<h3>MCP: the tool server</h3>" + table([dict(zip(["Topic", "Detail"], row)) for row in sc.MCP_FACTS])
            + tiles([("Tools", str(len(tools)), ""), ("Read-only", str(sum(t["Type"] == "Read" for t in tools)), ""), ("Write", str(sum(t["Type"] == "Write" for t in tools)), "")])
            + table(tools) + "<p class='cap'>Read from lead_engine/mcp_server.py. The dealer copilot uses a separate set of 5 read-only tools defined in lead_engine/copilot.py.</p>")


APPEND = {"architecture": about_architecture, "agents": about_agents, "schema": about_schema, "rules": about_rules, "scoring": about_scoring, "ai": about_ai,
          "machines": leads_machines, "score-eval": eval_score, "llm-eval": eval_llm, "cost": eval_cost, "risks": eval_risks}
REPLACE = {"dq": leads_dq}
PREPEND = {"confidence": eval_confidence}
BLOCK_AFTER: dict = {}
