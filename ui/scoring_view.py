"""About Project > Scoring: all leads at a glance, how the 0-100 score is built, and a data-level worked example."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from lead_engine.signals import build_signals, correlate

FACTORS = ["severity", "corroboration", "value", "urgency", "recency"]
NAME = {"severity": "Severity", "corroboration": "Corroboration", "value": "Value", "urgency": "Urgency", "recency": "Recency"}
COLOR = {"Severity": "#0072B2", "Corroboration": "#E69F00", "Value": "#009E73", "Urgency": "#CC79A7", "Recency": "#56B4E9"}
SEV_NAMES = {4: "Critical", 3: "High", 2: "Medium", 1: "Low"}
KIND_LABEL = {"TELEMATICS": "Telematics alert", "REPAIR_ORDER": "Repair order", "INSPECTION": "Inspection", "QUOTE": "Quote",
              "ENGAGEMENT": "Customer contact", "MAINTENANCE_DUE": "Maintenance due", "CONTRACT_WINDOW": "Service contract"}


def _max_points(cfg) -> dict[str, int]:
    s = cfg.scoring
    return {"severity": max(s["severity"].values()), "corroboration": s["corroboration"]["three_plus"],
            "value": s["value_max"], "urgency": s["urgency"], "recency": s["recency"]["within_7"]}


def band_of(score: float, cfg) -> str:
    b = cfg.scoring["bands"]
    return "High" if score >= b["High"] else "Medium" if score >= b["Medium"] else "Low"


def _rec(s) -> dict:
    return {"Record": s.signal_id, "Date": s.date.date(), "Type": KIND_LABEL.get(s.kind, s.kind), "What": s.summary}


def explain_score(d, cluster, cfg, max_quote: float, max_quote_id: str = "") -> list[dict]:
    """Re-derive each factor from the cluster, in words, with the exact records used. Mirrors lead_engine/scoring.py."""
    s, out = cfg.scoring, []
    mx = _max_points(cfg)

    # severity ---------------------------------------------------------------------------
    tel = [x for x in cluster.of_kind("TELEMATICS") if x.status == "Active"]
    insp = cluster.of_kind("INSPECTION")
    # Strongest evidence wins, exactly as score_cluster does it. This used to read "if tel ...
    # elif insp ...", which is the shape score_cluster was fixed out of: a Low alert landing on
    # an inspection finding scored 4 here and 12 in the engine, and nothing compared them.
    candidates = [(s["base_severity"], "No alert or inspection (maintenance or contract lead)", [])]
    if tel:
        top = max(x.severity for x in tel)
        candidates.append((s["severity"].get(SEV_NAMES.get(top, "Low"), 0),
                           f"Strongest active alert is {SEV_NAMES.get(top, 'Low')} "
                           f"({max(tel, key=lambda x: x.severity).signal_id})",
                           [_rec(x) for x in sorted(tel, key=lambda x: x.date)]))
    if insp:
        candidates.append((s["inspection_severity"], "An inspection found the problem",
                           [_rec(x) for x in insp]))
    sev, why, recs = max(candidates, key=lambda x: x[0])
    out.append(("severity", sev, why, recs, ""))

    # corroboration ----------------------------------------------------------------------
    kinds = [k for k in ("TELEMATICS", "REPAIR_ORDER", "INSPECTION", "QUOTE") if cluster.of_kind(k)]
    cs = s["corroboration"]
    base = cs["one"] if len(kinds) <= 1 else cs["two"] if len(kinds) == 2 else cs["three_plus"]
    parts = [f"{len(kinds)} independent source type(s) agree ({', '.join(k.lower().replace('_', ' ') for k in kinds) or 'none'}) = {base}"]
    cor = base
    resp = [e for e in cluster.of_kind("ENGAGEMENT") if e.status.lower() != "no response"]
    if resp:
        cor += cs["engagement_bonus"]
        parts.append(f"+{cs['engagement_bonus']} customer responded before")
    if len({x.date for x in tel if x.severity >= 2}) >= 2:
        cor += cs["repeat_bonus"]
        parts.append(f"+{cs['repeat_bonus']} repeated Medium/High alerts on different days")
    cap = cs["three_plus"]
    if cor > cap:
        parts.append(f"capped at {cap}")
    recs = [{"Source type": KIND_LABEL[k], "Records": ", ".join(x.signal_id for x in cluster.of_kind(k)),
             "Count": len(cluster.of_kind(k))} for k in kinds]
    recs += [{"Source type": "Customer contact (bonus)", "Records": e.signal_id, "Count": 1} for e in resp]
    out.append(("corroboration", min(cor, cap), "; ".join(parts), recs, ""))

    # value ------------------------------------------------------------------------------
    fixed = bool(cluster.of_kind("MAINTENANCE_DUE", "CONTRACT_WINDOW"))
    quotes = cluster.of_kind("QUOTE")
    ros = cluster.of_kind("REPAIR_ORDER")
    money = [{"Record": q.signal_id, "Type": "Quote", "Date": q.date.date(), "Status": q.status.title(),
              "Amount": float(q.attrs.get("amount", 0) or 0)} for q in quotes]
    money += [{"Record": r_.signal_id, "Type": "Repair estimate", "Date": r_.date.date(), "Status": r_.status.title(),
               "Amount": float(r_.attrs.get("estimate", 0) or 0)} for r_ in ros]
    if fixed:
        val, why, calc = s["fixed_value"], "Maintenance and contract leads get a fixed value score (no quote to scale)", ""
    else:
        top_amt = max((m["Amount"] for m in money), default=0.0)
        raw = top_amt / max_quote * s["value_max"] if max_quote else 0.0
        val = round(raw)
        top_id = next((m["Record"] for m in money if m["Amount"] == top_amt), "")
        why = (f"Largest amount at stake {top_amt:,.0f} ({top_id}) vs the biggest quote in the data {max_quote:,.0f} "
               f"= {top_amt / max_quote:.0%} of {s['value_max']} points") if max_quote else "No quote data"
        calc = (f"{top_amt:,.0f} ÷ {max_quote:,.0f}{' (' + max_quote_id + ')' if max_quote_id else ''} × {s['value_max']} "
                f"= {raw:.2f} → rounded to {val}")
    out.append(("value", val, why, money, calc))

    # urgency ----------------------------------------------------------------------------
    rec_text = " ".join(str(x.attrs.get("recommendation", "")) for x in insp).lower()
    maint = cluster.of_kind("MAINTENANCE_DUE")
    triggers, recs = [], []
    # Name the trigger that actually fired. `if d.urgent` printed "a Critical active alert" for
    # every urgent lead, including contract and maintenance leads whose clusters hold no
    # telematics record at all.
    critical = [x for x in cluster.of_kind("TELEMATICS") if x.status == "Active" and x.severity >= 4]
    if critical:
        triggers.append("a Critical active alert")
        recs += [_rec(x) for x in critical]
    if "before" in rec_text or "immediately" in rec_text:
        triggers.append("an inspection says to act before use / immediately")
        recs += [{"Record": x.signal_id, "Trigger": "Inspection recommendation", "Text": x.attrs.get("recommendation", "")}
                 for x in insp if any(w in str(x.attrs.get("recommendation", "")).lower() for w in ("before", "immediately"))]
    if any(m.attrs["hours_due"] for m in maint):
        triggers.append("service is due by operating hours")
        recs += [{"Record": m.signal_id, "Trigger": "Hours due", "Text": m.summary} for m in maint]
    if any(w.status == "RENEWAL" for w in cluster.of_kind("CONTRACT_WINDOW")):
        triggers.append("a contract is in its renewal window")
        recs += [{"Record": w.signal_id, "Trigger": "Renewal window", "Text": w.summary} for w in cluster.of_kind("CONTRACT_WINDOW")]
    # The engine also honours an urgency carried in from the cluster rules (BR13 on a Critical
    # finding, for one), so an urgent lead with none of the four local triggers is still urgent -
    # say so rather than print a reason that is not there.
    if d.urgent and not triggers:
        triggers.append("the rules that decided this lead marked it time-critical")
    out.append(("urgency", s["urgency"] if d.urgent else 0,
                ("Urgent because " + " and ".join(triggers)) if triggers else "Nothing marks this as time-critical", recs, ""))

    # recency ----------------------------------------------------------------------------
    dated = sorted((x for x in cluster.signals if x.kind != "ENGAGEMENT"), key=lambda x: x.date, reverse=True)
    newest = dated[0].date
    age, rs = (cfg.as_of - newest).days, s["recency"]
    rec = rs["within_7"] if age <= 7 else rs["within_30"] if age <= 30 else rs["older"]
    recs = [{**_rec(x), "Age (days)": (cfg.as_of - x.date).days} for x in dated[:4]]
    out.append(("recency", rec, f"Newest evidence is {age} day(s) old ({newest:%d %b %Y}): "
                                f"<=7 days {rs['within_7']}, <=30 days {rs['within_30']}, older {rs['older']}", recs, ""))
    return [{"key": k, "name": NAME[k], "points": p, "max": mx[k], "why": w, "records": rr, "calc": c} for k, p, w, rr, c in out]


def factor_importance(leads, cfg) -> pd.DataFrame:
    """Across all leads: how many points each factor contributes and how many leads fall a band without it."""
    total = sum(d.score for d in leads) or 1
    rows = []
    for k in FACTORS:
        pts = [d.score_breakdown.get(k, 0) for d in leads]
        drops = [d for d in leads if band_of(d.score - d.score_breakdown.get(k, 0), cfg) != d.band]
        rows.append({"Factor": NAME[k], "Max": _max_points(cfg)[k], "Average": round(sum(pts) / len(pts), 1),
                     "Share of all points": f"{sum(pts) / total:.0%}", "Leads that drop a band without it": len(drops)})
    return pd.DataFrame(rows)


def _all_leads_chart(leads, cfg):
    s = cfg.scoring
    rows = [{"Lead": f"{d.asset_id} · {d.subsystem}", "Factor": NAME[k], "Points": d.score_breakdown.get(k, 0), "Total": d.score}
            for d in leads for k in FACTORS]
    df, order = pd.DataFrame(rows), [f"{d.asset_id} · {d.subsystem}" for d in leads]
    stack = alt.Chart(df).mark_bar(size=18).encode(
        y=alt.Y("Lead:N", sort=order, title=None, axis=alt.Axis(labelLimit=240, ticks=False, domain=False)),
        x=alt.X("Points:Q", title="Score (stacked by factor)", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("Factor:N", scale=alt.Scale(domain=list(COLOR), range=list(COLOR.values())),
                        legend=alt.Legend(orient="top", title=None), sort=list(COLOR)),
        order=alt.Order("Factor:N"), tooltip=["Lead", "Factor", "Points", "Total"])
    lbl = alt.Chart(pd.DataFrame({"Lead": order, "Total": [d.score for d in leads]})).mark_text(
        align="left", dx=5, fontWeight="bold").encode(y=alt.Y("Lead:N", sort=order), x="Total:Q", text="Total:Q")
    rules = alt.Chart(pd.DataFrame({"x": [s["bands"]["Medium"], s["bands"]["High"]]})).mark_rule(
        strokeDash=[4, 4], color="#8a94a0").encode(x="x:Q")
    return (stack + lbl + rules).properties(height=26 * len(order)).configure_view(stroke=None)


def render(ctx: dict) -> None:
    r, cfg = ctx["r"], ctx["r"].cfg
    s, mx = cfg.scoring, _max_points(cfg)
    leads = r.leads
    st.subheader("How the priority score works")
    st.markdown("Each lead gets **0 to 100 points** from five visible factors. There is no hidden model: the points "
                "are simple rules over the lead's own evidence, and the same inputs always give the same score.")
    cols = st.columns(len(FACTORS) + 1)
    for c, k in zip(cols, FACTORS):
        c.metric(NAME[k], f"up to {mx[k]}")
    cols[-1].metric("Total", f"{sum(mx.values())}")
    if not leads:
        st.info("No leads to score.")
        return

    # ------------------------------------------------------------ PART 1: explanation
    st.markdown("### Part 1 · How it works")
    st.markdown("#### How points are earned")
    st.table(pd.DataFrame([
        ("Severity", "How serious is the strongest signal?",
         f"Critical {s['severity']['Critical']} · High {s['severity']['High']} · Medium {s['severity']['Medium']} · Low {s['severity']['Low']} "
         f"(strongest *active* alert). No alert but an inspection: {s['inspection_severity']}. Maintenance/contract: {s['base_severity']}."),
        ("Corroboration", "How many independent record types agree?",
         f"1 type = {s['corroboration']['one']}, 2 = {s['corroboration']['two']}, 3+ = {s['corroboration']['three_plus']} "
         f"(types: alerts, repair orders, inspections, quotes). +{s['corroboration']['engagement_bonus']} if the customer responded before; "
         f"+{s['corroboration']['repeat_bonus']} for repeated Medium/High alerts on different days. Capped at {s['corroboration']['three_plus']}."),
        ("Value", "How much money is at stake?",
         f"Largest quote or repair estimate in the lead ÷ the biggest quote in the data × {s['value_max']}. "
         f"Maintenance and contract leads get a fixed {s['fixed_value']}."),
        ("Urgency", "Must someone act soon?",
         f"{s['urgency']} if there is a Critical alert, an inspection saying act before use or immediately, service due by hours, "
         "or a contract in its renewal window. Otherwise 0."),
        ("Recency", "How fresh is the newest evidence?",
         f"Newest record <=7 days old = {s['recency']['within_7']}, <=30 days = {s['recency']['within_30']}, older = {s['recency']['older']}."),
    ], columns=["Factor", "Question it answers", "How points are earned"]))
    st.caption("Numbers are read live from the configuration; edit them in Business rules > Tunable parameters.")

    # ------------------------------------------------------------ priority band
    st.markdown("#### What the priority band means")
    bd = s["bands"]
    counts = pd.Series([d.band for d in leads]).value_counts()
    st.table(pd.DataFrame([
        ("High", f"{bd['High']} to 100", int(counts.get("High", 0)), "Work these first"),
        ("Medium", f"{bd['Medium']} to {bd['High'] - 1}", int(counts.get("Medium", 0)), "Normal follow-up"),
        ("Low", f"0 to {bd['Medium'] - 1}", int(counts.get("Low", 0)), "Later; the evidence is thinner"),
    ], columns=["Band", "Score range", "Leads now", "Suggested use"]))
    st.markdown("- The band is only a **label worked out from the score**. It adds no evidence of its own.\n"
                "- It does **not** change whether something is a lead, who must approve it, or whether it is flagged URGENT. "
                "The queue sorts by URGENT first, then by score, not by band.\n"
                f"- The cut-offs are set in `config.yaml` (`bands: High {bd['High']}, Medium {bd['Medium']}`) and can be changed in "
                "Business rules > Tunable parameters. All leads re-band at once.")

    # ------------------------------------------------------------ PART 2: the numbers
    st.divider()
    st.markdown("### Part 2 · The numbers across all leads")
    st.markdown("#### All leads ranked: where each score comes from")
    st.altair_chart(_all_leads_chart(leads, cfg))
    st.caption(f"Leads are listed in queue order. Dashed lines mark the band thresholds: Medium from {s['bands']['Medium']}, High from {s['bands']['High']}.")
    imp = factor_importance(leads, cfg)
    st.markdown("**How much each factor matters across these leads**")
    st.dataframe(imp, hide_index=True)
    top_swing = imp.sort_values("Leads that drop a band without it", ascending=False).iloc[0]
    st.caption(f"Reading it: *{top_swing['Factor']}* moves the most leads between bands "
               f"({top_swing['Leads that drop a band without it']} of {len(leads)} would drop a band without it).")

    # ------------------------------------------------------------ PART 3: explanation of one lead
    st.divider()
    st.markdown("### Part 3 · One lead, step by step")
    st.markdown("#### Worked example: pick a lead")
    label = {f"#{i + 1}  {d.asset_id} · {d.customer_name} · {d.subsystem} (score {d.score})": d for i, d in enumerate(leads)}
    d = label[st.selectbox("Lead", list(label), key="sc-lead")]
    quotes = r.ds.quotes
    max_quote = float(quotes["amount"].max())
    max_id = str(quotes.loc[quotes["amount"].idxmax(), "quote_id"])
    cl = next((c for c in correlate(build_signals(r.ontology.machine_context(d.asset_id), cfg), cfg)
               if set(c.ids) == set(d.signal_ids)), None)
    if cl is None:
        st.info("Step-by-step detail is not available for this lead (for example a simulated fast-lane alert).")
        return
    steps = explain_score(d, cl, cfg, max_quote, max_id)
    by_key = {x["key"]: x for x in steps}
    total = sum(x["points"] for x in steps)
    ok = {x["key"]: x["points"] for x in steps} == d.score_breakdown

    with st.container(border=True):
        h1, h2 = st.columns([3, 1])
        h1.markdown(f"**{d.asset_id} · {d.subsystem}** — " + " + ".join(str(x["points"]) for x in steps) + f" = **{total}**")
        h2.metric("Band", d.band)
        for x in steps:
            a, b = st.columns([1, 4])
            a.markdown(f"**{x['name']}**  \n{x['points']} / {x['max']}")
            b.progress(min(x["points"] / x["max"], 1.0) if x["max"] else 0.0, text=x["why"])
        st.caption(f"Band rule: High if score >= {s['bands']['High']}, Medium if >= {s['bands']['Medium']}, otherwise Low. "
                   f"{d.score} is **{d.band}**." + ("" if ok else " (Note: the step-by-step text differs from the engine here; the score shown is the engine's.)"))

    # ------------------------------------------------------------ importance of each factor for THIS lead
    st.markdown("**How much each factor matters for this lead**")
    rows = []
    for x in steps:
        without = d.score - x["points"]
        rows.append({"Factor": x["name"], "Points": x["points"], "Share of score": f"{x['points'] / d.score:.0%}" if d.score else "0%",
                     "Score without it": without, "Band without it": band_of(without, cfg),
                     "Changes band?": "yes" if band_of(without, cfg) != d.band else "no"})
    st.dataframe(pd.DataFrame(rows), hide_index=True)

    # ------------------------------------------------------------ value, in depth
    val = by_key["value"]
    st.markdown("**Value score in depth: the money at stake**")
    with st.container(border=True):
        v1, v2, v3, v4 = st.columns(4)
        all_vals = sorted((x.score_breakdown.get("value", 0) for x in leads), reverse=True)
        v1.metric("Value points", f"{val['points']} / {val['max']}")
        v2.metric("Share of this score", f"{val['points'] / d.score:.0%}")
        v3.metric("Rank by value", f"{all_vals.index(val['points']) + 1} of {len(leads)}", help="Ties share the better rank")
        no_val = d.score - val["points"]
        v4.metric("Score without value", no_val, f"{band_of(no_val, cfg)} band", delta_color="off")
        if val["calc"]:
            st.markdown(f"**Calculation:** `{val['calc']}`")
        elif val["points"]:
            st.markdown(f"**Calculation:** fixed {val['points']} points for maintenance and contract leads, because there is no quote to scale.")
        if val["records"]:
            money = pd.DataFrame(val["records"])
            st.dataframe(money, hide_index=True, column_config={"Amount": st.column_config.NumberColumn(format="%d")})
            st.caption("Records in this lead that carry an amount. The largest one drives the value score.")
        top_up = d.score - val["points"] + val["max"]
        st.markdown(
            f"**Why value counts.** The same fault is worth chasing sooner when more money is at stake, so value is "
            f"worth up to **{val['max']} of 100 points**. It is deliberately capped: value alone cannot lift a weak lead into "
            f"High. For this lead, the best case (a quote as large as the biggest in the data, {max_quote:,.0f} · {max_id}) would give "
            f"**{top_up}** ({band_of(top_up, cfg)}); with no value at all it would be **{no_val}** ({band_of(no_val, cfg)}).")
        st.markdown(f"Across all {len(leads)} leads, value points range from **{min(all_vals)}** to **{max(all_vals)}**.")
        vdf = pd.DataFrame([{"Lead": f"{x.asset_id} · {x.subsystem}", "Value points": x.score_breakdown.get("value", 0),
                             "Selected": x.opportunity_id == d.opportunity_id} for x in leads]).sort_values("Value points", ascending=False)
        order = list(vdf["Lead"])
        vchart = alt.Chart(vdf).mark_bar(size=14, cornerRadiusEnd=3).encode(
            y=alt.Y("Lead:N", sort=order, title=None, axis=alt.Axis(labelLimit=220, ticks=False, domain=False)),
            x=alt.X("Value points:Q", title=None, scale=alt.Scale(domain=[0, val["max"] + 2])),
            color=alt.condition(alt.datum.Selected, alt.value("#009E73"), alt.value("#b7c0c8")),
            tooltip=["Lead", "Value points"])
        st.altair_chart(vchart.properties(height=20 * len(vdf)).configure_view(stroke=None))
        st.caption("Value points for every lead; the selected lead is highlighted in green.")

    # ------------------------------------------------------------ the records behind the other factors
    st.markdown("**The exact records behind each factor**")
    for k, title in [("severity", "Severity: which alert or inspection set the level"),
                     ("corroboration", "Corroboration: which source types agree"),
                     ("urgency", "Urgency: what made it time-critical"),
                     ("recency", "Recency: how old the newest evidence is")]:
        x = by_key[k]
        with st.expander(f"{title} · {x['points']}/{x['max']}"):
            st.markdown(x["why"])
            if x["records"]:
                st.dataframe(pd.DataFrame(x["records"]), hide_index=True,
                             column_config={c: st.column_config.TextColumn(width="large") for c in ("What", "Text") if c in x["records"][0]})
            else:
                st.caption("No records contribute points to this factor for this lead.")

    # ------------------------------------------------------------ reading the score
    st.markdown("#### Reading the score")
    bands = pd.Series([x.band for x in leads]).value_counts()
    b = st.columns(3)
    for col, name in zip(b, ["High", "Medium", "Low"]):
        col.metric(f"{name} priority", int(bands.get(name, 0)))
    c1, c2 = st.columns(2)
    c1.markdown("**How leads are ordered**\n1. Urgent leads are pinned first\n2. Then higher score\n"
                "3. Ties: higher severity, then machine ID\n\nThe dealer sees this order in the lead queue.")
    c2.markdown("**What the score is not**\n- Not a probability of winning the deal\n- Not used for eligibility: rules BR01-BR15 decide that first\n"
                "- Weights are proposals; tune them with the business in *Business rules > Tunable parameters*\n"
                "- Rejections and recorded outcomes are the evidence for tuning")
