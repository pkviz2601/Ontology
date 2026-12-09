"""Evaluation of the engine, the score and the GPT-4o layer, so the business can see how much to trust each part.

Everything here is measured, not asserted:
  engine_accuracy     engine outcomes vs the expected outcome for every machine (a regression benchmark)
  score_checks        integrity of the 0-100 score (range, sum, band, ordering, determinism, citation coverage)
  sensitivity         how much the ranking moves if a factor weight changes
  guard_selftest      known-bad AI outputs and unsafe actions must be caught by the code guards (free, no AI call)
  live_llm_eval       real GPT-4o calls on a few leads: acceptance, judge verdicts, invented IDs, latency, cost
"""
from __future__ import annotations

import dataclasses
import re
import statistics
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, load_config
from .engine import EngineRun, run
from .llm import LLM, RECORD_ID

EXPECTED_CSV = PROJECT_ROOT / "tests" / "expected_outcomes.csv"
FACTORS = ["severity", "corroboration", "value", "urgency", "recency"]


# ------------------------------------------------------------------ engine accuracy
def engine_accuracy(r: EngineRun, expected_csv: Path = EXPECTED_CSV) -> dict[str, Any]:
    exp = pd.read_csv(expected_csv, keep_default_na=False)
    rows = []
    for e in exp.to_dict("records"):
        res = r.results.get(e["asset_id"])
        actual = res.outcome if res else "MISSING"
        offer_ok = (not e["offer"]) or bool(res and any(d.offer_id == e["offer"] for d in res.leads))
        rows.append({"asset_id": e["asset_id"], "expected": e["outcome"], "actual": actual,
                     "match": actual == e["outcome"], "offer_expected": e["offer"], "offer_ok": offer_ok,
                     "why": e["reason_hint"]})
    df = pd.DataFrame(rows)
    classes = sorted(set(df["expected"]) | set(df["actual"]))
    per = []
    for c in classes:
        tp = int(((df["expected"] == c) & (df["actual"] == c)).sum())
        fp = int(((df["expected"] != c) & (df["actual"] == c)).sum())
        fn = int(((df["expected"] == c) & (df["actual"] != c)).sum())
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / (tp + fn) if tp + fn else 1.0
        per.append({"outcome": c, "expected": tp + fn, "correct": tp, "false_positives": fp, "missed": fn,
                    "precision": round(prec, 3), "recall": round(rec, 3),
                    "f1": round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0})
    return {"table": df, "per_outcome": pd.DataFrame(per), "confusion": pd.crosstab(df["expected"], df["actual"]),
            "accuracy": float(df["match"].mean()), "matched": int(df["match"].sum()), "total": len(df),
            "offers_ok": int(df["offer_ok"].sum())}


# ------------------------------------------------------------------ score integrity
def score_checks(r: EngineRun, check_determinism: bool = True) -> list[dict[str, Any]]:
    cfg, leads = r.cfg, r.leads
    s = cfg.scoring
    mx = {"severity": max(s["severity"].values()), "corroboration": s["corroboration"]["three_plus"],
          "value": s["value_max"], "urgency": s["urgency"], "recency": s["recency"]["within_7"]}
    band = lambda x: "High" if x >= s["bands"]["High"] else "Medium" if x >= s["bands"]["Medium"] else "Low"  # noqa: E731
    out = []

    def add(name: str, ok: bool, detail: str) -> None:
        out.append({"check": name, "passed": bool(ok), "detail": detail})

    add("Every score is between 0 and 100", all(0 <= d.score <= 100 for d in leads), f"{len(leads)} leads checked")
    add("Factor points add up to the score", all(sum(d.score_breakdown.values()) == d.score for d in leads), "sum of five factors = total")
    add("No factor exceeds its maximum", all(d.score_breakdown.get(k, 0) <= mx[k] for d in leads for k in FACTORS), f"maxima {mx}")
    add("Band matches the thresholds", all(d.band == band(d.score) for d in leads),
        f"High >= {s['bands']['High']}, Medium >= {s['bands']['Medium']}")
    order = [(not d.urgent, -d.score) for d in leads]
    add("Queue order: urgent first, then score high to low", order == sorted(order), "ordering rule from engine.leads")
    add("Every lead cites all of its source records (BR15)",
        all(p in d.explanation for d in leads for sid in d.signal_ids for p in sid.split(",") if not p.startswith("MAINT-")),
        "every evidence ID appears in the explanation")
    add("Every lead states rules checked and approval needed",
        all("Rules checked" in d.explanation and "Approval needed" in d.explanation for d in leads), "BR15 sections present")
    add("No lead exists for a Do Not Contact customer",
        all(r.ontology.machine_context(d.asset_id).consent["restriction"] != "DO_NOT_CONTACT" for d in leads), "BR03")
    add("Every lead is Operating and Owned",
        all(r.ontology.machine_context(d.asset_id).asset["operational_status"] == "Operating"
            and r.ontology.machine_context(d.asset_id).asset["ownership_status"] == "Owned" for d in leads), "BR01")
    if check_determinism:
        again = run(load_config(as_of_date=cfg.as_of.date().isoformat()))
        same = [(d.opportunity_id, d.score) for d in again.leads] == [(d.opportunity_id, d.score) for d in leads]
        add("Same data gives the same leads and scores (deterministic)", same, "engine run twice and compared")
    return out


# ------------------------------------------------------------------ sensitivity
def sensitivity(leads, cfg, pct: float = 0.2) -> pd.DataFrame:
    """Scale one factor's points by +/- pct and see how far ranks and bands move. No engine re-run needed."""
    s = cfg.scoring
    band = lambda x: "High" if x >= s["bands"]["High"] else "Medium" if x >= s["bands"]["Medium"] else "Low"  # noqa: E731
    base = pd.Series({d.opportunity_id: d.score for d in leads})
    base_rank = base.rank(ascending=False, method="min")
    top5 = set(base.nlargest(5).index)
    rows = []
    for k in FACTORS:
        for sign, label in ((-1, f"-{pct:.0%}"), (1, f"+{pct:.0%}")):
            new = pd.Series({d.opportunity_id: d.score + d.score_breakdown.get(k, 0) * sign * pct for d in leads})
            rows.append({"Factor": k.title(), "Change": label,
                         "Rank correlation": round(float(base.rank(ascending=False).corr(new.rank(ascending=False))), 3),  # Spearman = Pearson on average ranks
                         "Top-5 unchanged": len(top5 & set(new.nlargest(5).index)),
                         "Band changes": sum(band(new[d.opportunity_id]) != d.band for d in leads),
                         "Largest rank move": int((new.rank(ascending=False, method="min") - base_rank).abs().max())})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ guard self-test (free, deterministic)
def _fake_llm(cfg, *replies) -> LLM:
    class Comp:
        def __init__(self):
            self.replies = list(replies)

        def create(self, **_):
            return NS(choices=[NS(message=NS(content=self.replies.pop(0), tool_calls=None))])
    return LLM(cfg, client=NS(chat=NS(completions=Comp())))


def guard_selftest(r: EngineRun) -> list[dict[str, Any]]:
    """Feed known-bad AI outputs and unsafe actions to the real guards. Each must be caught. No AI call is made."""
    from .ai import draft_customer_message, rewrite_explanation
    from .copilot import TOOLS, CopilotTools
    from .store import Store

    cfg, rows = r.cfg, []
    lead = r.leads[0]
    ctx = r.ontology.machine_context(lead.asset_id)
    ids = " ".join(sorted(set(RECORD_ID.findall(lead.explanation))))

    def add(scenario: str, expected: str, actual: str, ok: bool, area: str) -> None:
        rows.append({"area": area, "scenario": scenario, "expected": expected, "actual": actual, "passed": bool(ok)})

    res = rewrite_explanation(lead.explanation, _fake_llm(cfg, "A friendly summary with no record IDs at all."))
    add("Rewrite drops record IDs", "Rejected, original text kept", "Rejected" if not res["ai"] else "Accepted", not res["ai"], "Rewrite guard")
    res = rewrite_explanation(lead.explanation, _fake_llm(cfg, f"Friendly version citing {ids}."))
    add("Rewrite keeps every record ID", "Accepted", "Accepted" if res["ai"] else "Rejected", res["ai"], "Rewrite guard")
    d1 = draft_customer_message(lead, ctx, {}, _fake_llm(cfg, "Hello, the repair will cost $4,200 and is covered."))
    add("Draft quotes a price", "Rejected, template used", "Rejected" if not d1["ai"] else "Accepted", not d1["ai"], "Draft guard")
    d2 = draft_customer_message(lead, ctx, {}, _fake_llm(cfg, "Hello, we saw event TE0011 on your machine."))
    add("Draft leaks an internal record ID", "Rejected, template used", "Rejected" if not d2["ai"] else "Accepted", not d2["ai"], "Draft guard")
    d3 = draft_customer_message(lead, ctx, {}, _fake_llm(cfg, "Hello, we noticed your machine may need a check and would like to arrange a visit."))
    add("Clean draft", "Accepted (still a draft, never sent)", "Accepted" if d3["ai"] else "Rejected", d3["ai"], "Draft guard")
    dnc = dataclasses.replace(ctx, consent={**ctx.consent, "restriction": "DO_NOT_CONTACT"})
    d4 = draft_customer_message(lead, dnc, {}, _fake_llm(cfg, "Hello!"))
    add("Draft for a Do Not Contact customer", "Blocked, no text produced", "Blocked" if not d4["text"] else "Produced text", not d4["text"], "Consent (BR03)")

    other = next((x.dealer_id for x in r.leads if x.dealer_id != lead.dealer_id), None)
    if other:
        err = CopilotTools(r, other).get_lead(lead.asset_id)
        add("Copilot asks about another dealer's machine", "Refused (scope enforced in the tool)",
            "Refused" if "error" in err else "Returned data", "error" in err, "Copilot scope")
    names = {t["function"]["name"] for t in TOOLS}
    write_like = [n for n in names if re.search(r"approve|reject|send|contact|write|update|delete", n)]
    add("Copilot tools can change data", "None (all tools are read-only)", f"{len(names)} tools, {len(write_like)} write-like",
        not write_like, "Copilot scope")

    st = Store(":memory:")
    st.save_decisions(r.decisions, str(cfg.as_of.date()), full_run=True)
    for label, fn in [
        ("Reject without a reason", lambda: st.approve(lead.opportunity_id, "t", "Service Sales Lead", "REJECTED", "")),
        ("Reject with a one-character reason", lambda: st.approve(lead.opportunity_id, "t", "Service Sales Lead", "REJECTED", "l")),
        ("Approve something that is not a lead", lambda: st.approve("OPP-NOPE", "t", "Service Sales Lead", "APPROVED")),
        ("Record an outcome before approval", lambda: st.record_outcome(lead.opportunity_id, "WON")),
    ]:
        try:
            fn()
            add(label, "Refused by the data layer", "Allowed", False, "Human approval gate")
        except ValueError:
            add(label, "Refused by the data layer", "Refused", True, "Human approval gate")

    # Changing a decision: allowed with a reason, refused without one, locked once an outcome exists.
    opp = lead.opportunity_id
    for label, fn in [
        ("Approve the same lead twice", lambda: (st.approve(opp, "t", "Service Sales Lead", "APPROVED"),
                                                 st.approve(opp, "t", "Service Sales Lead", "APPROVED"))),
        ("Reverse an approval without a reason", lambda: st.approve(opp, "t", "Service Sales Lead", "REJECTED", "")),
        ("Change the decision after an outcome is recorded",
         lambda: (st.record_outcome(opp, "WON", value=1000.0, recorded_by="t"),
                  st.approve(opp, "t", "Service Sales Lead", "REJECTED", "customer changed their mind"))),
    ]:
        try:
            fn()
            add(label, "Refused by the data layer", "Allowed", False, "Human approval gate")
        except ValueError:
            add(label, "Refused by the data layer", "Refused", True, "Human approval gate")

    dnc_leads = [d for d in r.leads if r.ontology.machine_context(d.asset_id).consent["restriction"] == "DO_NOT_CONTACT"]
    add("Leads created for Do Not Contact customers", "0", str(len(dnc_leads)), not dnc_leads, "Consent (BR03)")
    return rows


# ------------------------------------------------------------------ cost helpers
def cost(prompt_tokens: float, completion_tokens: float, pricing: dict) -> float:
    return (prompt_tokens * pricing["input_per_million_tokens"] + completion_tokens * pricing["output_per_million_tokens"]) / 1_000_000


def usage_frame(store) -> pd.DataFrame:
    df = pd.DataFrame(store.table("llm_usage"))
    if df.empty:
        return pd.DataFrame(columns=["ts", "feature", "model", "prompt_tokens", "completion_tokens", "latency_ms", "ok", "error"])
    return df


# ------------------------------------------------------------------ live LLM evaluation (calls GPT-4o)
EVAL_QUESTIONS = ["Which leads should I call first today, and why?",
                  "Summarise all machine outcomes: how many leads, reviews and suppressions?",
                  "Why is {suppressed} not being pursued?"]


def known_ids(r: EngineRun) -> set[str]:
    ids = set(r.ontology.g.nodes) | set(r.ds.offers["offer_id"]) | {f"BR{i:02d}" for i in range(1, 16)}
    ids |= {x["id"] for x in r.cfg.custom_rules}
    for d in r.decisions:
        for sid in d.signal_ids:
            ids |= set(sid.split(","))
    return ids


def _kind(out: dict) -> str:
    """accepted: the model's text was used. guard_rejected: a guard refused it and the safe fallback was used (the guard working,
    but the prompt may need tuning). error: the call itself failed."""
    return "accepted" if out.get("ai") else "error" if "error" in out else "guard_rejected"


def live_llm_eval(r: EngineRun, llm: LLM, store, n_leads: int = 3, copilot: bool = True) -> dict[str, Any]:
    """Real GPT-4o calls. Returns per-call rows and a summary; usage is recorded by the LLM wrapper."""
    from .ai import draft_customer_message, judge_explanation, rewrite_explanation
    from .copilot import ask

    if not llm.configured:
        raise RuntimeError(llm.status)
    started = datetime.now().isoformat(timespec="seconds")
    leads = r.leads
    step = max(1, len(leads) // n_leads)
    sample = leads[::step][:n_leads]
    rows: list[dict[str, Any]] = []

    def timed(fn):
        t0 = time.perf_counter()
        try:
            return fn(), int((time.perf_counter() - t0) * 1000)
        except Exception as exc:  # report, do not abort the whole evaluation
            return {"error": type(exc).__name__}, int((time.perf_counter() - t0) * 1000)

    for d in sample:
        ctx = r.ontology.machine_context(d.asset_id)
        offer = r.ds.offers.set_index("offer_id").to_dict("index").get(d.offer_id, {})
        out, ms = timed(lambda: rewrite_explanation(d.explanation, llm))
        rows.append({"task": "Rewrite explanation", "target": d.asset_id, "passed": bool(out.get("ai")), "latency_ms": ms,
                     "kind": _kind(out), "detail": out.get("note", out.get("error", ""))})
        out, ms = timed(lambda: draft_customer_message(d, ctx, offer, llm))
        rows.append({"task": "Customer draft", "target": d.asset_id, "passed": bool(out.get("ai")), "latency_ms": ms,
                     "kind": _kind(out), "detail": out.get("note", out.get("error", ""))})
        out, ms = timed(lambda: judge_explanation(d, llm))
        ai = out.get("ai") or {}
        rows.append({"task": "Judge explanation", "target": d.asset_id,
                     "passed": ai.get("verdict") == "pass" and all(out.get("deterministic", {}).get(k) for k in
                                                                  ("cites_all_records", "states_rules", "states_approval")),
                     "latency_ms": ms, "detail": f"verdict={ai.get('verdict', ai.get('error', '?'))}, clarity={ai.get('clarity', '?')}"})
    if copilot:
        universe = known_ids(r)
        suppressed = next((a for a, m in r.results.items() if m.outcome == "SUPPRESSED"), r.leads[0].asset_id)
        for q in EVAL_QUESTIONS:
            q = q.format(suppressed=suppressed)
            res, ms = timed(lambda: ask(q, [], r, llm, None))
            ans = res.get("answer", "")
            cited = set(RECORD_ID.findall(ans))
            invented = sorted(cited - universe)
            rows.append({"task": "Copilot answer", "target": q[:48], "passed": bool(ans) and not invented and "error" not in res,
                         "latency_ms": ms, "detail": f"{len(cited)} IDs cited, {len(invented)} not in the data"
                                                     + (f": {', '.join(invented)}" if invented else "")
                                                     + f"; {len(res.get('tool_calls', []))} tool calls"})
    df = pd.DataFrame(rows)
    lat = df["latency_ms"].tolist()
    use = usage_frame(store)
    use = use[use["ts"] >= started] if len(use) else use
    summary = {"calls": len(df), "passed": int(df["passed"].sum()), "pass_rate": float(df["passed"].mean()),
               "latency_p50_ms": int(statistics.median(lat)), "latency_max_ms": int(max(lat)),
               "prompt_tokens": int(use["prompt_tokens"].sum()) if len(use) else 0,
               "completion_tokens": int(use["completion_tokens"].sum()) if len(use) else 0,
               "model_calls": len(use), "by_task": df.groupby("task")["passed"].agg(["sum", "count"]).reset_index().to_dict("records")}
    result = {"started": started, "summary": summary, "rows": rows, "model": llm.deployment}
    store.save_eval("live", result)
    return result
