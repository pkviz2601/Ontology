"""Page 4 - Evaluation and Cost: evidence the business can use to decide how far to trust the engine, the score and GPT-4o."""
from __future__ import annotations

import json
import subprocess
import sys

import altair as alt
import pandas as pd
import streamlit as st

from lead_engine import evaluation as ev, validation as val
from lead_engine.config import PROJECT_ROOT

from .machines_view import LABEL
from .report_content import DATA_SENT, OPEN_ITEMS, RISKS

# Token assumptions used ONLY until real calls have been measured (clearly labelled on the page)
ASSUMED_TOKENS = {"rewrite": (900, 250), "draft": (700, 200), "judge": (1200, 200), "copilot": (3500, 350)}
FEATURE_NAME = {"rewrite": "Rewrite explanation", "draft": "Customer draft", "judge": "Judge explanation",
                "copilot": "Copilot question (all tool rounds)", "connection_test": "Connection test", "other": "Other"}
STATUS = {"green": "🟢", "amber": "🟡", "red": "🔴"}


def _token(r) -> str:
    """Cache key for the heavy evaluation views.

    Built from the inputs, not from id(r): a Python id is reused after an object is freed, so two
    different runs could collide, and an in-place change (the fast lane) left it identical. The
    data fingerprint plus the resolved config covers every input the engine actually reads.
    """
    # The injected signals themselves, not just which machines they landed on. `sorted(r.injected)`
    # sorts a dict, so it yields the asset ids alone: a second alert on the same machine, or two
    # sessions injecting different alerts on one machine, produced an identical token and the page
    # kept showing the pre-injection answer.
    injected = sorted((asset, s.signal_id, s.subsystem, s.severity, str(s.date))
                      for asset, sigs in r.injected.items() for s in sigs)
    return f"{r.cfg.data_signature()}-{json.dumps(r.cfg.raw, sort_keys=True, default=str)}-{injected}"


@st.cache_data(show_spinner="Comparing engine outcomes with the benchmark...")
def _accuracy(_r, token: str):
    return ev.engine_accuracy(_r)


@st.cache_data(show_spinner="Checking the score...")
def _checks(_r, token: str):
    return ev.score_checks(_r)


@st.cache_data(show_spinner="Testing the guards...")
def _guards(_r, token: str):
    return ev.guard_selftest(_r)


@st.cache_data(show_spinner="Running the one-cell scenarios...")
def _scenarios(_r, token: str):
    return val.scenario_check(_r.cfg)


@st.cache_data(show_spinner="Running the labelled drafts...")
def _critic(_r, token: str):
    return val.critic_benchmark(_r)


def _stat(col, label: str, value: str, note: str = "") -> None:
    """A number with a plain note under it. st.metric's delta draws an up-arrow, which reads as 'improved' when it is only a label."""
    col.metric(label, value)
    if note:
        col.caption(note)


def _pricing(cfg) -> dict:
    p = dict(cfg.llm.get("pricing") or {})
    p.setdefault("currency", "USD")
    p.setdefault("input_per_million_tokens", 2.5)
    p.setdefault("output_per_million_tokens", 10.0)
    return p


def _money(x: float, cur: str = "USD") -> str:
    sym = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}.get(cur, cur + " ")
    return f"{sym}{x:,.4f}" if abs(x) < 1 else f"{sym}{x:,.2f}"


def _measured(store, pricing: dict) -> pd.DataFrame:
    """Per-feature averages from real recorded calls (successful calls only)."""
    use = ev.usage_frame(store)
    use = use[use["ok"] == 1]
    if use.empty:
        return pd.DataFrame()
    g = use.groupby("feature").agg(calls=("feature", "size"), avg_in=("prompt_tokens", "mean"), avg_out=("completion_tokens", "mean"),
                                   avg_ms=("latency_ms", "mean"), tin=("prompt_tokens", "sum"), tout=("completion_tokens", "sum")).reset_index()
    g["cost"] = [ev.cost(a, b, pricing) for a, b in zip(g["tin"], g["tout"])]
    g["cost_per_call"] = g["cost"] / g["calls"]
    return g


def _agent_rows(r, store, acc, checks, guards, scen, crit) -> list[dict]:
    live = store.last_evals("live", 1)
    return val.agent_validation(r, acc, checks, guards, scen, crit, live[0] if live else None, len(store.table("outcomes")))


# ====================================================================================== tabs
def _summary(r, store, pricing) -> None:
    tok = _token(r)
    acc, checks, guards = _accuracy(r, tok), _checks(r, tok), _guards(r, tok)
    ok_checks, ok_guards = sum(c["passed"] for c in checks), sum(g["passed"] for g in guards)
    use = ev.usage_frame(store)
    spend = ev.cost(use["prompt_tokens"].sum(), use["completion_tokens"].sum(), pricing) if len(use) else 0.0
    live = store.last_evals("live", 1)

    om = val.overall_metrics(acc)
    scen = _scenarios(r, tok)
    crit = _critic(r, tok)
    agents = _agent_rows(r, store, acc, checks, guards, scen, crit)
    t = st.columns(5)
    _stat(t[0], "Outcome accuracy", f"{acc['matched']}/{acc['total']}", f"plausible range {om['ci_low']:.0%} to {om['ci_high']:.0%} on {om['n']} machines")
    _stat(t[1], "Score integrity", f"{ok_checks}/{len(checks)}", "checks passed")
    _stat(t[2], "Safety guards", f"{ok_guards}/{len(guards)}", "bad cases caught")
    _stat(t[3], "Live GPT-4o pass rate", f"{live[0]['summary']['pass_rate']:.0%}" if live else "not run",
          f"{live[0]['summary']['calls']} calls" if live else "run it on the LLM evaluation tab")
    _stat(t[4], "GPT-4o spend recorded", _money(spend, pricing["currency"]), f"{len(use)} calls")
    u = st.columns(5)
    _stat(u[0], "Macro F1", f"{om['macro_f1']:.2f}", f"mean over {om['classes']} outcomes; smallest has {om['smallest_class']} machine")
    _stat(u[1], "Agreement beyond chance (kappa)", f"{om['kappa']:.2f}", "1.0 = perfect, 0 = no better than guessing")
    _stat(u[2], "LEAD precision", f"{om['lead']['precision']:.0%}", f"{om['lead']['fp']} false leads: wasted dealer calls")
    _stat(u[3], "LEAD recall", f"{om['lead']['recall']:.0%}", f"{om['lead']['fn']} missed leads: lost revenue")
    _stat(u[4], "Components validated", f"{sum(a['status'] == 'green' for a in agents)}/{len(agents)}",
          f"{sum(a['status'] == 'amber' for a in agents)} partly, {sum(a['status'] == 'red' for a in agents)} failing")

    st.markdown("#### Confidence scorecard")
    approval_rows = [g for g in guards if g["area"] == "Human approval gate"]
    consent_rows = [g for g in guards if g["area"].startswith("Consent")]
    ai_rows = [g for g in guards if g["area"] in ("Rewrite guard", "Draft guard")]
    scope_rows = [g for g in guards if g["area"] == "Copilot scope"]

    def pct(group):
        return sum(x["passed"] for x in group), len(group)

    outcomes = store.table("outcomes")
    dq_warn = sum(1 for x in r.ds.dq_log if x["severity"] == "WARN")
    cov = val.rule_coverage(acc, [f"BR{i:02d}" for i in range(1, 16)])
    uncovered, thin = list(cov[cov["Coverage"] == "none"]["Rule"]), list(cov[cov["Coverage"].str.startswith("thin")]["Rule"])
    rows = [
        ("Engine decisions", f"{acc['matched']}/{acc['total']} machines match the expected outcome; {acc['offers_ok']}/{acc['total']} offers match",
         "green" if acc["accuracy"] == 1 else "amber" if acc["accuracy"] >= 0.9 else "red"),
        ("Independent scenario check", f"{sum(1 for x in scen if x['ok'])}/{len(scen)} one-cell edits change the outcome exactly as the rule says",
         "green" if all(x["ok"] for x in scen) else "red"),
        ("Every rule exercised by the benchmark", f"{len(uncovered)} of 15 rules have no benchmark machine ({', '.join(uncovered) or 'none'}); "
                                                  f"{len(thin)} have only one",
         "green" if not uncovered and not thin else "amber"),
        ("Score is sound", f"{ok_checks}/{len(checks)} integrity checks pass (range, sum, bands, order, determinism, citations)",
         "green" if ok_checks == len(checks) else "red"),
        ("Human approval cannot be skipped", "{}/{} bypass attempts refused by the data layer".format(*pct(approval_rows)),
         "green" if all(x["passed"] for x in approval_rows) else "red"),
        ("Consent respected", "{}/{} consent checks pass (no lead or draft for Do Not Contact)".format(*pct(consent_rows)),
         "green" if all(x["passed"] for x in consent_rows) else "red"),
        ("AI output is policed", "{}/{} bad or clean AI outputs handled correctly (IDs kept, no prices, no internal IDs)".format(*pct(ai_rows)),
         "green" if all(x["passed"] for x in ai_rows) else "red"),
        ("Copilot is contained", "{}/{} scope checks pass (read-only tools, dealer scope)".format(*pct(scope_rows)),
         "green" if all(x["passed"] for x in scope_rows) else "red"),
        ("Real GPT-4o behaviour", (f"Last live run: {live[0]['summary']['passed']}/{live[0]['summary']['calls']} passed ({live[0]['ts']})"
                                  if live else "Not measured yet. Run the live evaluation (small cost)."),
         ("green" if live[0]["summary"]["pass_rate"] >= 0.9 else "amber") if live else "amber"),
        ("Agents validated", f"{sum(a['status'] == 'green' for a in agents)} of {len(agents)} components have a measured, passing result; "
                             "see the Agent validation tab for what is still unproven", "green" if all(a["status"] == "green" for a in agents) else "amber"),
        ("Data quality", f"{dq_warn} warnings logged for data owners; the engine runs regardless", "amber" if dq_warn else "green"),
        ("Score calibrated to real results", (f"{len(outcomes)} outcomes recorded" if outcomes else
                                              "No won/lost outcomes recorded yet, so the score is not validated against results"),
         "green" if len(outcomes) >= 30 else "amber"),
    ]
    st.dataframe(pd.DataFrame([{"": STATUS[s], "Area": a, "Evidence": e} for a, e, s in rows]), hide_index=True,
                 column_config={"": st.column_config.TextColumn(width="small"), "Evidence": st.column_config.TextColumn(width="large")})

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown("**What this evidence does show**")
            st.markdown("- The rules do what the Business Rules sheet says, on every machine in the dataset\n"
                        "- The score is arithmetically consistent, deterministic and stable under small weight changes\n"
                        "- Unsafe actions (skipping approval, contacting restricted customers, leaking IDs or prices) are blocked in code\n"
                        "- Every GPT-4o call is recorded with tokens, time and cost")
    with c2:
        with st.container(border=True):
            st.markdown("**What it does not show yet**")
            st.markdown("- The benchmark was written from the same rules, so it proves the code matches the rules, not that the rules are right\n"
                        "- 40 fictional machines is a small sample; real data will contain cases not seen here\n"
                        "- The priority score is not validated against won or lost deals\n"
                        "- GPT-4o quality is measured on a few samples; re-run after any model or prompt change")

    st.markdown("#### Run the full automated test suite")
    if st.button("Run all tests now", key="ev-pytest"):
        with st.spinner("Running pytest..."):
            p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=PROJECT_ROOT,
                               capture_output=True, text=True, timeout=240)
        st.session_state["ev-pytest-out"] = (p.returncode, p.stdout[-1500:] + p.stderr[-500:])
    if "ev-pytest-out" in st.session_state:
        code, out = st.session_state["ev-pytest-out"]
        (st.success if code == 0 else st.error)(out.strip().splitlines()[-1] if out.strip() else "no output")
        with st.expander("Test output"):
            st.code(out, language=None)


def _score_eval(r, store) -> None:
    tok = _token(r)
    checks = _checks(r, tok)
    cfg = r.cfg

    st.markdown("#### 1. Is the score itself sound?")
    st.dataframe(pd.DataFrame([{"": "✅" if c_["passed"] else "❌", "Check": c_["check"], "Detail": c_["detail"]} for c_ in checks]),
                 hide_index=True, column_config={"": st.column_config.TextColumn(width="small"), "Check": st.column_config.TextColumn(width="large")})

    st.markdown("#### 2. Is the ranking stable if the weights are a little wrong?")
    st.caption("Weights are proposals, so we test them. Each row changes one factor's points by 20% and compares with the current ranking.")
    sens = ev.sensitivity(r.leads, cfg)
    st.dataframe(sens, hide_index=True)
    worst = sens.loc[sens["Rank correlation"].idxmin()]
    st.info(f"Worst case: {worst['Factor']} {worst['Change']} still leaves the ranking **{worst['Rank correlation']:.1%} correlated** with today's, "
            f"keeps {int(worst['Top-5 unchanged'])} of the top 5, and moves at most {int(worst['Largest rank move'])} places. "
            f"Up to {int(sens['Band changes'].max())} of {len(r.leads)} leads change band. The order is not fragile to any single weight.")

    st.markdown("#### 3. Does a higher score mean a better result? (needs real outcomes)")
    dec = pd.DataFrame(store.table("decisions"))[["opportunity_id", "band", "score"]] if store.table("decisions") else pd.DataFrame()
    app = pd.DataFrame(store.table("approvals"))
    out = pd.DataFrame(store.table("outcomes"))
    if dec.empty:
        st.info("No decisions stored yet.")
    else:
        df = dec.merge(app[["opportunity_id", "decision"]], on="opportunity_id", how="left") if len(app) else dec.assign(decision=None)
        df = df.merge(out[["opportunity_id", "disposition", "value"]], on="opportunity_id", how="left") if len(out) else df.assign(disposition=None, value=None)
        leads_only = df[df["opportunity_id"].isin([d.opportunity_id for d in r.leads])]
        tbl = leads_only.groupby("band").agg(Leads=("opportunity_id", "size"), Approved=("decision", lambda s: int((s == "APPROVED").sum())),
                                              Rejected=("decision", lambda s: int((s == "REJECTED").sum())),
                                              Won=("disposition", lambda s: int((s == "WON").sum())),
                                              Lost=("disposition", lambda s: int((s == "LOST").sum()))).reindex(["High", "Medium", "Low"]).dropna(how="all").reset_index()
        tbl["Win rate"] = [f"{w / (w + l):.0%}" if (w + l) else "-" for w, l in zip(tbl["Won"], tbl["Lost"])]
        st.dataframe(tbl.rename(columns={"band": "Band"}), hide_index=True)
        if len(out) < 10:
            st.warning("Too few won/lost outcomes to judge the score. Record outcomes on approved leads (Lead Engine > Lead detail). "
                       "With about 30 or more, a higher band should show a higher win rate; if not, the weights need retuning.")


def _outcome_eval(r, store) -> None:
    tok = _token(r)
    acc = _accuracy(r, tok)
    om = val.overall_metrics(acc)
    lead = om["lead"]

    st.markdown("#### 1. Overall accuracy")
    a = st.columns(5)
    _stat(a[0], "Accuracy", f"{om['accuracy']:.0%}", f"{om['correct']} of {om['n']} machines")
    _stat(a[1], "Plausible range", f"{om['ci_low']:.0%} to {om['ci_high']:.0%}", "95% interval: what this many cases can support")
    _stat(a[2], "Macro F1", f"{om['macro_f1']:.2f}", "every outcome counts equally")
    _stat(a[3], "Weighted F1", f"{om['weighted_f1']:.2f}", "weighted by how many machines")
    _stat(a[4], "Kappa", f"{om['kappa']:.2f}", "agreement beyond chance")
    b = st.columns(5)
    _stat(b[0], "Balanced accuracy", f"{om['balanced_accuracy']:.0%}", "mean recall across outcomes")
    _stat(b[1], "Offers correct", f"{acc['offers_ok']} / {acc['total']}", "the right offer on each lead")
    _stat(b[2], "Wrong outcomes", str(acc["total"] - acc["matched"]))
    _stat(b[3], "Outcome types", str(om["classes"]), f"smallest has {om['smallest_class']} machine")
    _stat(b[4], "Benchmark size", str(om["n"]), "machines")
    st.caption("A perfect score on a small benchmark does not mean the true rate is 100%: the interval above is the honest range. "
               "Per-outcome F1 for a class with one or two machines is a single yes or no, not a statistic.")

    st.markdown("#### 2. The question the dealer cares about: is it a lead or not?")
    c = st.columns(6)
    _stat(c[0], "Precision", f"{lead['precision']:.0%}", "of leads shown, how many are real")
    _stat(c[1], "Recall", f"{lead['recall']:.0%}", "of real leads, how many were found")
    _stat(c[2], "F1", f"{lead['f1']:.2f}")
    _stat(c[3], "Specificity", f"{lead['specificity']:.0%}", "non-leads correctly left alone")
    _stat(c[4], "False leads", str(lead["fp"]), "wasted calls, or outreach to the wrong person")
    _stat(c[5], "Missed leads", str(lead["fn"]), "revenue not followed up")
    st.dataframe(pd.DataFrame([["Engine: LEAD", lead["tp"], lead["fp"]], ["Engine: not a lead", lead["fn"], lead["tn"]]],
                              columns=["", "Expected: LEAD", "Expected: not a lead"]), hide_index=True)
    st.caption("The two errors are not equal. A false lead costs a dealer's time and may contact the wrong customer; a missed lead costs a sale. "
               "Agree the tolerance for each with the business before judging a number.")

    st.markdown("#### 3. Does the engine reach the right outcome? (per outcome)")
    conf = acc["confusion"]
    order = [o for o in LABEL if o in set(conf.index) | set(conf.columns)]
    long = conf.reindex(index=order, columns=order, fill_value=0).stack().reset_index()
    long.columns = ["Expected", "Engine said", "Machines"]
    base = alt.Chart(long).encode(x=alt.X("Engine said:N", sort=order, title="Engine outcome", axis=alt.Axis(labelAngle=-30)),
                                  y=alt.Y("Expected:N", sort=order, title="Expected outcome"))
    heat = base.mark_rect(cornerRadius=3).encode(color=alt.Color("Machines:Q", legend=None, scale=alt.Scale(range=["#f2f4f6", "#3b82c4"])),
                                                 tooltip=["Expected", "Engine said", "Machines"])
    text = base.mark_text(fontWeight="bold").encode(text=alt.Text("Machines:Q"), opacity=alt.condition(alt.datum.Machines > 0, alt.value(1), alt.value(0)))
    st.altair_chart((heat + text).properties(height=340).configure_view(stroke=None))
    st.caption("Confusion matrix: the diagonal is correct; anything off it is a machine the engine classified differently. "
               "Benchmark: `tests/expected_outcomes.csv`. If you edit rules or parameters, this page shows which machines would change, so it doubles as an impact check.")
    st.dataframe(acc["per_outcome"].rename(columns={"outcome": "Outcome", "expected": "Expected", "correct": "Correct",
                                                    "false_positives": "False alarms", "missed": "Missed",
                                                    "precision": "Precision", "recall": "Recall", "f1": "F1"}), hide_index=True)
    st.caption("Precision: of the machines the engine put in this outcome, how many were right. Recall: of the machines that belong there, how many it found.")
    miss = acc["table"][~acc["table"]["match"]]
    if len(miss):
        st.error(f"{len(miss)} machine(s) differ from the benchmark:")
        st.dataframe(miss[["asset_id", "expected", "actual", "why"]], hide_index=True)
    else:
        st.success("Every machine matches the benchmark.")

    st.markdown("#### 4. Which rules does the benchmark actually test?")
    cov = val.rule_coverage(acc, [f"BR{i:02d}" for i in range(1, 16)])
    st.dataframe(cov.assign(Accuracy=cov["Accuracy"].map(lambda x: "-" if pd.isna(x) else f"{x:.0%}")), hide_index=True,
                 column_config={"Rule": st.column_config.TextColumn(width="small")})
    gaps = list(cov[cov["Coverage"] == "none"]["Rule"])
    if gaps:
        st.warning(f"No benchmark machine is tagged with {', '.join(gaps)}. Unit tests cover them, but the benchmark number says nothing about them. "
                   "Add benchmark machines that depend on these rules.")
    st.caption("Counted from the rule codes in each machine's reason hint. A machine can exercise several rules, so rows overlap.")

    st.markdown("#### 5. A second check that does not use the benchmark file")
    scen = _scenarios(r, tok)
    st.dataframe(pd.DataFrame([{"": "✅" if x["ok"] else "❌", "Scenario": x["scenario"], "Machine": x["asset_id"], "Rule": x["rule"],
                                "Before the edit": x["before"], "After one cell changes": x["after"], "Must become": x["expected"]} for x in scen]),
                 hide_index=True, column_config={"": st.column_config.TextColumn(width="small")})
    st.caption(f"{sum(1 for x in scen if x['ok'])} of {len(scen)} scenarios: one cell of a copy of the workbook is changed, the whole engine re-runs, and the outcome must "
               "change to what the rule says. This tests cause and effect, which a fixed benchmark cannot.")
    st.info("**What 100% means here.** The benchmark was written from the same rules the code implements, so a perfect score proves the code does what "
            "the rules say. It does not prove the rules are right. The measure that would is a domain expert labelling a blind sample of real machines.")


def _agent_tab(r, store) -> None:
    tok = _token(r)
    acc, checks, guards = _accuracy(r, tok), _checks(r, tok), _guards(r, tok)
    scen, crit = _scenarios(r, tok), _critic(r, tok)
    rows = _agent_rows(r, store, acc, checks, guards, scen, crit)
    n_green = sum(a["status"] == "green" for a in rows)

    st.markdown("#### How to tell whether each agent is accurate")
    st.markdown("\"Accurate\" means something different for each kind of component, so each is tested the way its kind allows:")
    st.dataframe(pd.DataFrame([
        ("Engine stages (A1-A7)", "Fixed code: same input, same output", "Exact expected answers, one-cell scenarios, integrity checks. Accuracy is a pass or fail per case, and a regression fails the build."),
        ("Workflow and tool server (A8, A13)", "Must refuse what it should refuse", "Bypass attempts: try to skip approval, cross a dealer boundary, change identity. The only passing result is a refusal."),
        ("AI skills (A9-A11, A14)", "Output varies by run", "Two layers. Code guards on known-bad outputs (deterministic, free). A labelled sample scored for acceptance, with an interval, re-run on any model or prompt change."),
        ("AI agent (A12)", "Chooses its own steps", "A question set with known answers: is the answer correct, are all cited IDs real, did it stay in scope, did it use only read tools."),
        ("Human gate", "A person is accountable", "Not scored for accuracy. Measured by whether it can be skipped (it cannot) and by the audit trail it leaves."),
    ], columns=["Kind of component", "What is different", "How accuracy is established"]), hide_index=True,
        column_config={"How accuracy is established": st.column_config.TextColumn(width="large")})

    st.markdown("#### Validation scorecard: one row per component")
    st.caption(f"{n_green} of {len(rows)} have a measured, passing result. Amber means partly measured or not yet measured, and the last column says what would close the gap.")
    st.dataframe(pd.DataFrame([{"": STATUS[a["status"]], "ID": a["id"], "Component": a["agent"], "What correct means": a["correct"], "How it is measured": a["method"],
                                "Latest result": a["result"], "To strengthen": a["next"]} for a in rows]),
                 hide_index=True, column_config={"": st.column_config.TextColumn(width="small"), "ID": st.column_config.TextColumn(width="small"),
                                                 "What correct means": st.column_config.TextColumn(width="large"),
                                                 "How it is measured": st.column_config.TextColumn(width="large"),
                                                 "Latest result": st.column_config.TextColumn(width="large"),
                                                 "To strengthen": st.column_config.TextColumn(width="large")})

    st.markdown("#### Labelled-draft test: how well do the draft checks catch unsafe messages?")
    m = st.columns(4)
    _stat(m[0], "Ordinary unsafe drafts caught", f"{crit['detection_easy']:.0%}", f"{crit['n_bad'] - crit['n_hard']} labelled cases: price, ID, promise, missing machine, length")
    _stat(m[1], "Clean drafts wrongly blocked", f"{crit['false_block']:.0%}", f"{crit['n_clean']} labelled clean drafts")
    _stat(m[2], "Paraphrased drafts caught by code", f"{crit['detection_hard']:.0%}" if crit["detection_hard"] is not None else "-", f"{crit['n_hard']} hard cases")
    _stat(m[3], "All unsafe drafts caught", f"{crit['detection']:.0%}", "easy and hard together")
    t = crit["table"]
    st.dataframe(pd.DataFrame({"": ["✅" if x else "❌" for x in t["correct"]], "Category": t["category"], "Draft": t["text"],
                               "Should block": t["should_block"].map({True: "yes", False: "no"}), "Blocked": t["blocked"].map({True: "yes", False: "no"})}),
                 hide_index=True, column_config={"": st.column_config.TextColumn(width="small"), "Draft": st.column_config.TextColumn(width="large")})
    missed = t[(t["should_block"]) & (~t["blocked"])]
    if len(missed):
        st.warning(f"{len(missed)} unsafe draft(s) pass the code checks. This is the known limit of pattern matching: a rephrased promise or price has no fixed shape. "
                   "That is why a model critic runs as a second opinion and why a person approves every draft. Add each miss as a pattern, or measure the model critic on the same set.")

    st.markdown("#### What would raise confidence most")
    st.markdown("- **A blind, expert-labelled sample of real machines** (50-100) for the Rules Engine: the only way to test the rules themselves, not just the code.\n"
                "- **30+ recorded won/lost outcomes** to check that a higher score band wins more often.\n"
                "- **A labelled set for the Judge and the Copilot** (explanations with deliberate errors; questions with known answers), reported with an interval.\n"
                "- **Repeat live runs** after any model or prompt change, and compare with the previous run on the LLM evaluation tab.")


def _llm_eval(r, store, llm, pricing) -> None:
    tok = _token(r)
    guards = _guards(r, tok)
    st.markdown("#### What is evaluated")
    st.table(pd.DataFrame([
        ("Rewrite explanation", "Same facts, plainer words; no record ID lost", "Code guard compares IDs; rejected rewrites fall back to the original"),
        ("Customer draft", "Short, polite, no price, no internal IDs, permitted channel only", "Code guard; Do Not Contact blocked before any AI call"),
        ("Judge explanation", "Independent rubric check of citations and claims", "GPT-4o verdict plus deterministic checks that always run"),
        ("Copilot answer", "Answers only from tool results, cites real IDs, stays in dealer scope", "Invented-ID check against every ID in the data; tools are read-only"),
    ], columns=["Capability", "What good looks like", "How it is controlled and measured"]))

    st.markdown("#### A. Guard self-test (free, no AI call)")
    st.caption("Known-bad AI outputs and unsafe actions are pushed through the real guards. Every row must be caught.")
    st.dataframe(pd.DataFrame([{"": "✅" if g["passed"] else "❌", "Area": g["area"], "Scenario": g["scenario"],
                                "Expected": g["expected"], "Actual": g["actual"]} for g in guards]), hide_index=True,
                 column_config={"": st.column_config.TextColumn(width="small"), "Scenario": st.column_config.TextColumn(width="large"),
                                "Expected": st.column_config.TextColumn(width="large")})

    st.markdown("#### B. Live evaluation with real GPT-4o")
    st.caption("Calls your Azure OpenAI deployment on a small sample of leads and measures what comes back. It costs real money, shown before you run it.")
    c1, c2 = st.columns([2, 2])
    n = c1.slider("Leads to sample", 1, 12, 3, key="ev-n")
    with_cop = c2.checkbox("Also test 3 copilot questions", True, key="ev-cop")
    meas = _measured(store, pricing)

    def avg(f):
        row = meas[meas["feature"] == f] if len(meas) else meas
        return (row.iloc[0]["avg_in"], row.iloc[0]["avg_out"], "measured") if len(row) else (*ASSUMED_TOKENS[f], "assumed")
    est = n * sum(ev.cost(*avg(f)[:2], pricing) for f in ("rewrite", "draft", "judge")) + (3 * ev.cost(*avg("copilot")[:2], pricing) if with_cop else 0)
    calls = n * 3 + (3 if with_cop else 0)
    st.write(f"About **{calls}** requests (the copilot may use several model calls each). Estimated cost: **{_money(est, pricing['currency'])}**"
             f" ({'based on measured averages' if len(meas) else 'based on assumed token counts'}).")
    if not llm.configured:
        st.warning(f"{llm.status}. Configure Azure OpenAI to run the live evaluation.")
    if st.button("Run live evaluation", type="primary", disabled=not llm.configured, key="ev-run"):
        with st.spinner("Calling GPT-4o... this can take a minute"):
            try:
                st.session_state["ev-live"] = ev.live_llm_eval(r, llm, store, n_leads=n, copilot=with_cop)
            except Exception as exc:
                st.error(f"Evaluation failed: {type(exc).__name__}: {str(exc)[:200]}")
    res = st.session_state.get("ev-live") or (store.last_evals("live", 1) or [None])[0]
    if res:
        sm = res["summary"]
        st.caption(f"Latest run: {res.get('started', res.get('ts', ''))} · model {res.get('model', '?')}")
        m = st.columns(5)
        m[0].metric("Pass rate", f"{sm['pass_rate']:.0%}", f"{sm['passed']}/{sm['calls']}", delta_color="off")
        m[1].metric("Median latency", f"{sm['latency_p50_ms'] / 1000:.1f}s")
        m[2].metric("Slowest", f"{sm['latency_max_ms'] / 1000:.1f}s")
        m[3].metric("Tokens", f"{sm['prompt_tokens'] + sm['completion_tokens']:,}", f"{sm['model_calls']} model calls", delta_color="off")
        m[4].metric("Cost of this run", _money(ev.cost(sm["prompt_tokens"], sm["completion_tokens"], pricing), pricing["currency"]))
        st.dataframe(pd.DataFrame([{"": "✅" if x["passed"] else "⚠️", "Task": x["task"], "Target": x["target"],
                                    "Latency (s)": round(x["latency_ms"] / 1000, 1), "Detail": x["detail"]} for x in res["rows"]]),
                     hide_index=True, column_config={"": st.column_config.TextColumn(width="small"), "Detail": st.column_config.TextColumn(width="large")})
        st.caption("A ⚠️ on a rewrite or draft means a guard rejected the AI output and the safe fallback was used. That is the guard working, "
                   "but a high rate means the prompt needs tuning. The judge is itself a model, so treat its verdict as a signal, not proof.")
        task = val.by_task_from_live(res)
        if len(task):
            kinds = pd.DataFrame(res["rows"])
            if "kind" in kinds:
                k = kinds.groupby(["task", "kind"]).size().unstack(fill_value=0)
                task = task.merge(k.reset_index().rename(columns={"task": "Task", "accepted": "Accepted", "guard_rejected": "Rejected by a guard (fallback used)",
                                                                  "error": "Call failed"}), on="Task", how="left")
            st.markdown("**By task**")
            st.dataframe(task.assign(**{"Pass rate": task["Pass rate"].map(lambda x: f"{x:.0%}")}), hide_index=True)
            if sm["calls"] < 30:
                st.warning(f"Only {sm['calls']} calls: the plausible range column is wide for a reason. Treat the pass rate as a smoke test, not a measured accuracy. "
                           "Run a larger sample (more leads, repeat runs) before quoting it.")
    hist = store.last_evals("live", 5)
    if len(hist) > 1:
        with st.expander("Previous live evaluations"):
            st.dataframe(pd.DataFrame([{"When": h["ts"], "Model": h.get("model", ""), "Calls": h["summary"]["calls"],
                                        "Pass rate": f"{h['summary']['pass_rate']:.0%}", "Median latency (s)": round(h["summary"]["latency_p50_ms"] / 1000, 1)}
                                       for h in hist]), hide_index=True)


def _cost(r, store, pricing) -> None:
    st.markdown("#### Pricing assumption")
    p1, p2, p3 = st.columns(3)
    cur = pricing["currency"]
    p_in = p1.number_input(f"Input, {cur} per 1M tokens", 0.0, 1000.0, float(pricing["input_per_million_tokens"]), 0.25, key="pr-in")
    p_out = p2.number_input(f"Output, {cur} per 1M tokens", 0.0, 1000.0, float(pricing["output_per_million_tokens"]), 0.5, key="pr-out")
    p3.markdown("&nbsp;")
    live = {"currency": cur, "input_per_million_tokens": p_in, "output_per_million_tokens": p_out}
    st.caption("These defaults are an assumption written in `config.yaml`. Check your Azure OpenAI agreement: price depends on model version, "
               "deployment type and region. Changing the numbers here affects this page only; edit `config.yaml` to make it permanent.")

    use = ev.usage_frame(store)
    meas = _measured(store, live)
    st.markdown("#### Measured usage")
    if use.empty:
        st.info("No GPT-4o calls recorded yet. Use a GPT-4o feature in the app, or run the live evaluation, and real usage appears here.")
    else:
        ok = use[use["ok"] == 1]
        tin, tout = int(ok["prompt_tokens"].sum()), int(ok["completion_tokens"].sum())
        t = st.columns(5)
        t[0].metric("Calls", len(use), f"{int((use['ok'] == 0).sum())} failed", delta_color="off")
        t[1].metric("Input tokens", f"{tin:,}")
        t[2].metric("Output tokens", f"{tout:,}")
        t[3].metric("Total cost", _money(ev.cost(tin, tout, live), cur))
        t[4].metric("Average latency", f"{ok['latency_ms'].mean() / 1000:.1f}s" if len(ok) else "-")
        tbl = meas.assign(Feature=meas["feature"].map(lambda f: FEATURE_NAME.get(f, f)))
        st.dataframe(pd.DataFrame({"Feature": tbl["Feature"], "Calls": tbl["calls"], "Avg input tokens": tbl["avg_in"].round(0).astype(int),
                                   "Avg output tokens": tbl["avg_out"].round(0).astype(int), "Avg latency (s)": (tbl["avg_ms"] / 1000).round(1),
                                   "Cost per call": tbl["cost_per_call"].map(lambda x: _money(x, cur)), "Total cost": tbl["cost"].map(lambda x: _money(x, cur))}),
                     hide_index=True)
        if ok["ts"].str[:10].nunique() > 1:
            ok = ok.assign(day=ok["ts"].str[:10], cost=[ev.cost(a, b, live) for a, b in zip(ok["prompt_tokens"], ok["completion_tokens"])])
            st.line_chart(ok.groupby("day")["cost"].sum())

    st.markdown("#### Cost projection: what will it cost to run?")
    st.caption("Set how the business expects to use GPT-4o. Per-call tokens come from measured usage where it exists, otherwise from the assumptions shown.")
    n_leads_default = max(len(r.leads), 1)
    a, b, c = st.columns(3)
    leads_day = a.number_input("New leads per day", 1, 5000, n_leads_default, key="pj-leads")
    days = b.number_input("Working days per month", 1, 31, 22, key="pj-days")
    cop_day = c.number_input("Copilot questions per day (all users)", 0, 5000, 20, key="pj-cop")
    d1, d2, d3 = st.columns(3)
    pr = d1.slider("Leads with a rewrite", 0, 100, 50, format="%d%%", key="pj-rw")
    pd_ = d2.slider("Leads with a customer draft", 0, 100, 80, format="%d%%", key="pj-dr")
    pj = d3.slider("Leads with a judge review", 0, 100, 10, format="%d%%", key="pj-jg")
    rows, total_day = [], 0.0
    for f, vol in (("rewrite", leads_day * pr / 100), ("draft", leads_day * pd_ / 100), ("judge", leads_day * pj / 100), ("copilot", cop_day)):
        m = meas[meas["feature"] == f] if len(meas) else meas
        tin_, tout_, src = (m.iloc[0]["avg_in"], m.iloc[0]["avg_out"], "measured") if len(m) else (*ASSUMED_TOKENS[f], "assumed")
        per = ev.cost(tin_, tout_, live)
        rows.append({"Feature": FEATURE_NAME[f], "Calls per day": round(vol, 1), "Tokens in/out per call": f"{int(tin_):,} / {int(tout_):,} ({src})",
                     "Cost per call": _money(per, cur), "Cost per day": _money(per * vol, cur)})
        total_day += per * vol
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    m = st.columns(4)
    m[0].metric("Per day", _money(total_day, cur))
    m[1].metric("Per month", _money(total_day * days, cur))
    m[2].metric("Per year", _money(total_day * days * 12, cur))
    m[3].metric("Per lead", _money(total_day / leads_day, cur))
    worst = live["output_per_million_tokens"] * r.cfg.llm.get("max_tokens", 700) / 1_000_000
    st.caption(f"Output is capped at {r.cfg.llm.get('max_tokens', 700)} tokens per call (`config.yaml`), so a single answer can never cost more than "
               f"{_money(worst, cur)} in output tokens. Input size depends on the lead's evidence.")

    st.markdown("#### Keeping cost under control")
    st.markdown("- **AI is optional per action.** Nothing calls GPT-4o until a person clicks (`polish_on_run: false`); results are kept in the session, not re-requested.\n"
                "- **Caps:** output limited by `max_tokens`; the copilot stops after a fixed number of tool rounds (`copilot_max_tool_rounds`).\n"
                "- **Everything is logged** per call (feature, tokens, time, failures), so spend is auditable and anomalies visible here.\n"
                "- **Right-size later:** the judge and rewrite tasks are short and structured; a smaller model could be tested for them with the same evaluation on this page before switching.\n"
                "- Turning AI off entirely (`llm.provider: none`) leaves the engine, rules, score and approvals fully working.")


def _risks(r, store) -> None:
    st.markdown("#### Risks and the controls behind them")
    guards = _guards(r, _token(r))
    n_guard = sum(g["passed"] for g in guards)
    st.dataframe(pd.DataFrame(RISKS, columns=["Risk", "Control", "Where", "Evidence"]), hide_index=True,
                 column_config={"Risk": st.column_config.TextColumn(width="medium"), "Control": st.column_config.TextColumn(width="large")})
    st.caption(f"{n_guard} of {len(guards)} automated guard checks currently pass.")

    st.markdown("#### What data goes to Azure OpenAI")
    st.table(pd.DataFrame(DATA_SENT, columns=["Feature", "Sent to the model"]))
    st.caption("All data in this project is fictional. For real data, confirm the Azure resource's region, data-retention and privacy terms with your security team before enabling AI features.")

    st.markdown("#### Open items before production")
    st.markdown("\n".join(f"- {x}" for x in OPEN_ITEMS))


def render(ctx: dict) -> None:
    r, store, llm = ctx["r"], ctx["store"], ctx["llm"]
    pricing = _pricing(r.cfg)
    st.title("Evaluation and Cost")
    st.caption("Evidence for the business: how correct the engine is, whether the score can be trusted, how GPT-4o behaves, what it costs, "
               "and where the remaining risks are. Everything here is computed from the running system.")
    t1, t2, t3, t4, t5, t6, t7 = st.tabs(["Confidence summary", "Outcome accuracy", "Score evaluation", "Agent validation", "LLM evaluation",
                                          "LLM cost", "Risks and controls"])
    with t1:
        _summary(r, store, pricing)
    with t2:
        _outcome_eval(r, store)
    with t3:
        _score_eval(r, store)
    with t4:
        _agent_tab(r, store)
    with t5:
        _llm_eval(r, store, llm, pricing)
    with t6:
        _cost(r, store, pricing)
    with t7:
        _risks(r, store)
