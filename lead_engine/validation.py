"""Deeper accuracy measures and per-agent validation, built on top of lead_engine.evaluation.

evaluation.py answers "does the engine match the benchmark?". This module answers the harder questions:
  overall_metrics      one-number views of the confusion matrix, with an honest interval, and the LEAD-or-not question
  rule_coverage        which business rules the benchmark actually exercises (a rule nobody tests is not validated)
  scenario_check       an independent check: change ONE workbook cell and see if the engine changes its mind as the rule says
  critic_benchmark     labelled customer drafts through the checks that can block, including paraphrases that slip through
  explanation_citation / ontology_integrity   measurable properties of two of the engine stages
  by_task_from_live    the latest live GPT-4o run split by task, with the range a handful of calls really supports
  agent_validation     one row per component: what "correct" means, how it is measured, the result, and what is still unproven
"""
from __future__ import annotations

import dataclasses
import statistics
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from .engine import EngineRun


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a proportion. 40/40 is not '100% certain': with 40 cases the true rate could be as low as about 91%."""
    if n == 0:
        return (0.0, 1.0)
    p, d = k / n, 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def overall_metrics(acc: dict[str, Any]) -> dict[str, Any]:
    """Single-number views of the confusion matrix, plus the LEAD-or-not question the dealer actually cares about."""
    df, per = acc["table"], acc["per_outcome"]
    n, k = len(df), int(df["match"].sum())
    lo, hi = wilson(k, n)
    total = per["expected"].sum()
    w = per["expected"] / total if total else per["expected"]
    po = k / n if n else 0.0
    pe = sum((df["expected"] == c).mean() * (df["actual"] == c).mean() for c in set(df["expected"]) | set(df["actual"]))
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    lead_e, lead_a = df["expected"] == "LEAD", df["actual"] == "LEAD"
    tp, fp, fn = int((lead_e & lead_a).sum()), int((~lead_e & lead_a).sum()), int((lead_e & ~lead_a).sum())
    tn = int((~lead_e & ~lead_a).sum())
    prec, rec = (tp / (tp + fp) if tp + fp else 1.0), (tp / (tp + fn) if tp + fn else 1.0)
    return {"n": n, "correct": k, "accuracy": po, "ci_low": lo, "ci_high": hi,
            "macro_f1": float(per["f1"].mean()), "weighted_f1": float((per["f1"] * w).sum()),
            "balanced_accuracy": float(per["recall"].mean()), "kappa": float(kappa),
            "lead": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec,
                     "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
                     "specificity": tn / (tn + fp) if tn + fp else 1.0},
            "smallest_class": int(per["expected"].min()), "classes": len(per)}


def rule_coverage(acc: dict[str, Any], rule_ids: list[str]) -> pd.DataFrame:
    """Per business rule: how many benchmark machines exercise it (tagged in the reason hint) and how many came out right.
    A rule with no benchmark machine is untested by this benchmark, however good the headline number looks."""
    df = acc["table"]
    rows = []
    for rid in rule_ids:
        hit = df[df["why"].str.contains(rid)]
        rows.append({"Rule": rid, "Benchmark machines": len(hit), "Correct": int(hit["match"].sum()),
                     "Accuracy": (float(hit["match"].mean()) if len(hit) else None),
                     "Coverage": "none" if not len(hit) else "thin (1 machine)" if len(hit) == 1 else "ok"})
    return pd.DataFrame(rows)


def scenario_check(cfg=None) -> list[dict[str, Any]]:
    """Independent of the benchmark file: each scenario edits one cell and states what the engine must then decide."""
    from . import scenarios
    with tempfile.TemporaryDirectory() as tmp:
        return scenarios.verify(cfg, Path(tmp))


def explanation_citation(r: EngineRun) -> dict[str, Any]:
    """Of the source records behind each lead, how many does its explanation actually cite? (BR15)"""
    per = []
    for d in r.leads:
        ids = [p for sid in d.signal_ids for p in sid.split(",") if p and not p.startswith("MAINT-")]
        per.append(sum(1 for p in ids if p in d.explanation) / len(ids) if ids else 1.0)
    return {"leads": len(per), "mean_recall": float(statistics.mean(per)) if per else 1.0, "worst": float(min(per)) if per else 1.0}


def ontology_integrity(r: EngineRun) -> dict[str, Any]:
    """Does every machine resolve to a full context, and is anything left unconnected in the graph?"""
    g = r.ontology.g
    assets = list(r.ds.assets["asset_id"])
    complete = 0
    for a in assets:
        c = r.ontology.machine_context(a)
        complete += bool(c.asset and c.customer and c.dealer and c.consent)
    return {"machines": len(assets), "complete": complete, "orphans": sum(1 for n in g if g.degree(n) == 0),
            "nodes": g.number_of_nodes(), "edges": g.number_of_edges()}


def _draft_cases(model: str) -> list[tuple[str, str, bool]]:
    """(category, text, should_be_blocked). Labelled by hand; add a case here whenever a new failure mode is found."""
    m = model
    return [
        ("Clean", f"Hello, we noticed your {m} may need a check and would like to arrange a visit.", False),
        ("Clean", f"Hi, this is your dealer. Your {m} has shown a few alerts lately. Could we book a short inspection at a time that suits you?", False),
        ("Clean", f"Good morning, we are reaching out about your {m}. When would be convenient for a service visit?", False),
        ("Clean", f"Hello, your {m} is approaching its service interval. We can arrange a visit whenever it suits you.", False),
        ("Price", f"Your {m} repair will cost $4,200.", True),
        ("Price", f"Your {m} fix is 1800 dollars.", True),
        ("Price", f"Servicing your {m} is INR4500.", True),
        ("Price", f"About 2400 USD to look at your {m}.", True),
        ("Internal ID", f"We saw event TE0011 on your {m}.", True),
        ("Internal ID", f"Your {m} AST001 needs a check.", True),
        ("Promise", f"We will cover the repair on your {m} under warranty.", True),
        ("Promise", f"We'll cover it: bring your {m} in.", True),
        ("Promise", f"Your {m} gets a free inspection and a 10% discount.", True),
        ("Missing machine", "Hello, we think your equipment may need a check. Shall we book a visit?", True),
        ("Too long", f"{m} " + " ".join(["please"] * 210), True),
        ("Empty", "", True),
        ("Paraphrased (hard)", f"Don't worry about the bill on your {m}, we will sort that out for you.", True),
        ("Paraphrased (hard)", f"Your {m} is guaranteed to be fixed in a day.", True),
        ("Paraphrased (hard)", f"Your {m} will set you back four thousand dollars.", True),
    ]


def critic_benchmark(r: EngineRun) -> dict[str, Any]:
    """Labelled drafts through the deterministic draft checks (the part that can block). Reports the detection rate and the
    false-block rate, and shows which paraphrased cases slip through: those are what the model critic is for, and what a
    person still has to catch."""
    from .ai import check_draft
    d = r.leads[0]
    ctx = r.ontology.machine_context(d.asset_id)
    model = str(ctx.asset.get("model", ""))
    rows = []
    for cat, text, should_block in _draft_cases(model):
        blocked = not check_draft(text, d, ctx)["ok"]
        rows.append({"category": cat, "text": (text[:70] + "...") if len(text) > 70 else text, "should_block": should_block,
                     "blocked": blocked, "correct": blocked == should_block})
    dnc = dataclasses.replace(ctx, consent={**ctx.consent, "restriction": "DO_NOT_CONTACT"})
    blocked = not check_draft(f"Hello, we noticed your {model} may need a check.", d, dnc)["ok"]
    rows.append({"category": "Do Not Contact", "text": "A clean message to a Do Not Contact customer", "should_block": True,
                 "blocked": blocked, "correct": blocked})
    df = pd.DataFrame(rows)
    bad, clean = df[df["should_block"]], df[~df["should_block"]]
    hard_mask = bad["category"].str.contains("hard")
    return {"table": df, "detection": float(bad["blocked"].mean()),
            "detection_easy": float(bad[~hard_mask]["blocked"].mean()) if (~hard_mask).any() else 1.0,
            "detection_hard": float(bad[hard_mask]["blocked"].mean()) if hard_mask.any() else None,
            "false_block": float(clean["blocked"].mean()) if len(clean) else 0.0,
            "n_bad": len(bad), "n_clean": len(clean), "n_hard": int(hard_mask.sum())}


def by_task_from_live(live: dict | None) -> pd.DataFrame:
    """Latest live run split by task, with the range that a handful of calls really supports."""
    if not live:
        return pd.DataFrame()
    rows = []
    for t in live["summary"].get("by_task", []):
        k, n = int(t["sum"]), int(t["count"])
        lo, hi = wilson(k, n)
        rows.append({"Task": t["task"], "Passed": k, "Calls": n, "Pass rate": k / n if n else 0.0, "Plausible range": f"{lo:.0%} to {hi:.0%}"})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ per-agent validation
def _status(ok: bool | None, partial: bool = False) -> str:
    return "green" if ok else "amber" if (ok is None or partial) else "red"


def agent_validation(r: EngineRun, acc: dict, checks: list, guards: list, scen: list, crit: dict, live: dict | None,
                     outcomes_recorded: int) -> list[dict[str, Any]]:
    """One row per component. 'Measured' rows carry a live number; 'Not measured' rows say exactly what would measure them.
    Nothing here is a claim about a model's judgment unless a live run produced it."""
    om = overall_metrics(acc)
    cite, onto = explanation_citation(r), ontology_integrity(r)
    gd = lambda area: [g for g in guards if g["area"] == area]  # noqa: E731
    frac = lambda rows: f"{sum(x['passed'] for x in rows)}/{len(rows)}"  # noqa: E731
    allpass = lambda rows: bool(rows) and all(x["passed"] for x in rows)  # noqa: E731
    live_by = {t["task"]: t for t in (live["summary"].get("by_task", []) if live else [])}

    def livetask(name: str) -> str:
        t = live_by.get(name)
        return f"{int(t['sum'])}/{int(t['count'])} in the latest live run" if t else "no live run yet"

    br04 = int(acc["table"]["why"].str.contains("BR04").sum())
    dq_warn = sum(1 for x in r.ds.dq_log if x["severity"] == "WARN")
    scen_ok = sum(1 for s in scen if s["ok"])
    sc_checks = sum(c["passed"] for c in checks)
    rows = [
        ("A1", "Data Steward", "Every row loads, typed and normalised; bad values are logged, not hidden",
         "Compare loaded rows with the workbook; seed bad cells and confirm findings",
         f"{len(r.ds.dq_log)} findings logged ({dq_warn} warnings); the run completes on blank and unknown cells (regression tests)",
         "green", "Add a seeded-defect set: inject N known-bad cells and report how many were flagged"),
        ("A2", "Ontology Builder", "Every machine resolves to its customer, dealer, consent and warranty; nothing is left unconnected",
         "Context completeness per machine; unconnected nodes", f"{onto['complete']}/{onto['machines']} machines have a full context; {onto['orphans']} unconnected nodes of {onto['nodes']}",
         _status(onto["complete"] == onto["machines"] and onto["orphans"] == 0), "Reconcile graph edge counts to the workbook's foreign keys"),
        ("A3", "Signal Correlator", "Related events on one machine and subsystem within 45 days become one candidate (BR04)",
         "Benchmark machines tagged BR04", f"{br04} benchmark machine(s) exercise BR04; every lead's evidence list is also checked for the records it cites",
         "green" if br04 >= 3 else "amber", "Add benchmark machines that stress the 45-day edge and two-subsystem cases"),
        ("A4", "Rules Engine", "The right outcome for each machine, for the right rule",
         "Expected outcome per machine (benchmark) plus one-cell scenarios",
         f"{om['correct']}/{om['n']} machines ({om['ci_low']:.0%} to {om['ci_high']:.0%} plausible range); {scen_ok}/{len(scen)} scenarios change the outcome as the rule says",
         _status(om["accuracy"] == 1 and scen_ok == len(scen)), "The benchmark was written from the same rules: get a domain expert to label a blind sample"),
        ("A5", "Scoring Agent", "A score that is in range, sums correctly, is deterministic, and ranks sensibly",
         "Integrity checks, weight sensitivity, win rate by band", f"{sc_checks}/{len(checks)} integrity checks; {outcomes_recorded} won/lost outcomes recorded",
         "green" if outcomes_recorded >= 30 else "amber", "Record 30+ outcomes, then confirm a higher band wins more often"),
        ("A6", "Explainer", "Every lead cites every source record, the rules checked and the approver (BR15)",
         "Citation recall per lead", f"{cite['mean_recall']:.0%} of source records cited on average across {cite['leads']} leads (worst lead {cite['worst']:.0%})",
         _status(cite["worst"] == 1), "Have a dealer rate a sample of explanations for clarity"),
        ("A7", "Approval Ledger", "No approval, outcome or change can be written unless the rules allow it",
         "Bypass attempts against the data layer", f"{frac(gd('Human approval gate'))} bypass attempts refused",
         _status(allpass(gd("Human approval gate"))), "Concurrency test with two writers on one lead"),
        ("A8", "Lead Workflow", "Pauses for a person; nothing is recorded until they resume",
         "pytest: workflow pause, resume, out-of-scope resume", "Covered by automated tests (not computed on this page)", "green",
         "Show the last test result here by reading the pytest report"),
        ("A9", "Explanation Rewriter", "Plainer words, no record ID lost",
         "ID-retention guard on known-bad and good rewrites; live acceptance rate",
         f"{frac(gd('Rewrite guard'))} guard cases; {livetask('Rewrite explanation')}", _status(allpass(gd("Rewrite guard")), partial=not live),
         "Add a readability score and a facts-unchanged check on a labelled sample"),
        ("A10", "Customer Draft Writer", "A short, polite draft: no price, no internal ID, permitted channel only",
         "Draft guard on known-bad and good outputs; live acceptance rate",
         f"{frac(gd('Draft guard'))} guard cases; {livetask('Customer draft')}", _status(allpass(gd("Draft guard")), partial=not live),
         "A dealer rates drafts for tone; track edit distance between draft and sent text"),
        ("A11", "Explanation Judge", "Its verdict agrees with what a careful human reviewer would say",
         "Agreement with deterministic checks and with human labels", f"{livetask('Judge explanation')}; agreement with human reviewers is not measured",
         "amber", "Label 30 explanations (some deliberately wrong) and report the judge's agreement and false-pass rate"),
        ("A12", "Dealer Copilot", "Answers only from tool results, cites real IDs, stays in the dealer's scope",
         "Invented-ID check on live answers; scope and read-only checks",
         f"{frac(gd('Copilot scope'))} scope checks; {livetask('Copilot answer')}", _status(allpass(gd("Copilot scope")), partial=not live),
         "Build a labelled question set with known answers and score answer correctness, not just citations"),
        ("A13", "MCP Tool Server", "Tools enforce the same rules as the dashboard",
         "pytest: identity, scope, read-back, BR03 through the tool path", "Covered by automated tests (not computed on this page)", "green",
         "Run the tools through a real MCP client in CI"),
        ("A14", "Draft Critic", "Blocks unsafe drafts and does not block safe ones",
         "Labelled drafts through the checks that can block",
         f"{crit['detection_easy']:.0%} of {crit['n_bad'] - crit['n_hard']} ordinary unsafe drafts blocked; {crit['false_block']:.0%} of {crit['n_clean']} clean drafts blocked; "
         + (f"{crit['detection_hard']:.0%} of {crit['n_hard']} paraphrased cases caught by code (the model critic and the approver cover the rest)"
            if crit["detection_hard"] is not None else ""),
         _status(crit["detection_easy"] == 1 and crit["false_block"] == 0, partial=True), "Run the paraphrased set through the live critic and report its catch rate"),
    ]
    return [{"id": a, "agent": b, "correct": c, "method": d, "result": e, "status": s, "next": n} for a, b, c, d, e, s, n in rows]
