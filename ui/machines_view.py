"""All machines tab: searchable, filterable, colour-coded, with a drill-down for the selected machine."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

LABEL = {  # outcome -> (icon + friendly name, group)
    "LEAD": ("🟢 Lead", "Lead"),
    "REVIEW": ("🟠 Human review", "Needs a person"),
    "WARRANTY_REVIEW": ("🟠 Warranty review", "Needs a person"),
    "ATTACH_TO_REPAIR": ("🔧 Attach to open repair", "Already handled"),
    "BEING_WORKED": ("💬 Quote being worked", "Already handled"),
    "WON": ("🏆 Quote already won", "Already handled"),
    "DEFERRED": ("⏳ Deferred", "Already handled"),
    "SUPPRESSED": ("🚫 Suppressed", "Not pursued"),
    "NO_LEAD": ("⚪ No lead", "Not pursued"),
}
MEANING = {  # outcome -> plain-English meaning (also shown on About Project > Data)
    "LEAD": "Qualifies; goes to a person for approval",
    "NO_LEAD": "Not enough evidence",
    "SUPPRESSED": "Blocked by a rule such as consent or ownership",
    "REVIEW": "Uncertain; a person must check (BR14)",
    "WARRANTY_REVIEW": "Routed to the warranty team (BR13)",
    "ATTACH_TO_REPAIR": "Joined to an open repair (BR05)",
    "BEING_WORKED": "A quote is already being worked or a draft is in progress (BR06)",
    "DEFERRED": "Customer asked to be called back (BR09), or a budget decline is under 30 days old (BR07)",
    "WON": "A quote was already accepted",
}
RULE_ICON = {"PASS": "✅", "INFO": "ℹ️", "SUPPRESS": "🚫", "REVIEW": "🟠", "DEFER": "⏳", "FAIL": "❌"}


def distribution(outcomes: pd.Series) -> pd.DataFrame:
    """Counts per outcome in pipeline-priority order (LABEL order). 'Name' is the label without its icon."""
    counts = outcomes.value_counts()
    rows = [{"Outcome": LABEL[o][0].split(" ", 1)[1], "Group": LABEL[o][1], "Machines": int(counts[o]), "Order": i}
            for i, o in enumerate(LABEL) if o in counts.index]
    return pd.DataFrame(rows)


def outcome_chart(outcomes: pd.Series) -> alt.Chart:
    """Horizontal bars in priority order: full labels, one hue, the count printed at the end of each bar."""
    data = distribution(outcomes)
    order = list(data["Outcome"])
    base = alt.Chart(data).encode(
        y=alt.Y("Outcome:N", sort=order, title=None, axis=alt.Axis(labelLimit=320, labelFontSize=13, ticks=False,
                                                                     domain=False, labelPadding=8)),
        x=alt.X("Machines:Q", title=None, axis=None, scale=alt.Scale(domain=[0, max(data["Machines"]) * 1.12])),
        tooltip=["Outcome", "Group", "Machines"])
    bars = base.mark_bar(size=24, cornerRadiusEnd=4, color="#3b82c4")
    labels = base.mark_text(align="left", dx=6, fontSize=13, fontWeight="bold").encode(text="Machines:Q")
    return (bars + labels).properties(height=34 * len(data)).configure_view(stroke=None)


def _frame(r, dealer_id: str | None) -> pd.DataFrame:
    rows = []
    for _, m in r.machine_table().iterrows():
        res = r.results[m["asset_id"]]
        d0 = res.decisions[0]
        if dealer_id and d0.dealer_id != dealer_id:
            continue
        label, group = LABEL.get(m["outcome"], (m["outcome"], "Other"))
        rows.append({
            "Machine": m["asset_id"], "Model": r.ontology.node(m["asset_id"])["model"],
            "Customer": d0.customer_name, "Dealer": f"{d0.dealer_id} {d0.dealer_name}",
            "Outcome": label, "Group": group, "Reason": m["reason"], "Offer": m["offer"],
            "Rules": m["rules"], "Evidence": m["evidence"], "_outcome": m["outcome"]})
    return pd.DataFrame(rows)


def render(ctx: dict) -> None:
    r = ctx["r"]
    df = _frame(r, ctx["dealer_id"])
    if df.empty:
        st.info("No machines for this dealer.")
        return
    st.caption("Every machine gets a decision with a rule-based reason, including the ones that are not leads. "
               "Click a row to see exactly why.")

    # ------------------------------------------------------------ summary tiles
    groups = df["Group"].value_counts()
    t = st.columns(4)
    for col, (name, hint) in zip(t, [("Lead", "ready for approval"), ("Needs a person", "review tasks"),
                                     ("Already handled", "repair, quote, deferred"), ("Not pursued", "suppressed or no signal")]):
        col.metric(name, int(groups.get(name, 0)), hint, delta_color="off")

    with st.expander("What does each outcome mean?"):
        counts = df["_outcome"].value_counts()
        st.dataframe(pd.DataFrame([{"Outcome": LABEL[o][0], "Meaning": m, "Machines shown": int(counts.get(o, 0))}
                                   for o, m in MEANING.items()]), hide_index=True,
                     column_config={"Meaning": st.column_config.TextColumn(width="large")})

    # ------------------------------------------------------------ filters
    text = st.text_input("Search", placeholder="machine, customer, model, rule (BR13), record ID (Q003), reason...",
                         key="mv-search")
    cnt = df["Outcome"].value_counts()
    outcomes = [LABEL[o][0] for o in LABEL if LABEL[o][0] in cnt.index]
    st.markdown("**Outcome** (click to filter; click again to clear)")
    picked_out = st.pills("Outcome", outcomes, selection_mode="multi", key="mv-outcome", label_visibility="collapsed",
                          format_func=lambda x: f"{x} · {cnt.get(x, 0)}")
    chosen = picked_out or outcomes  # nothing selected = show all
    if picked_out:
        rev = {LABEL[o][0]: o for o in LABEL}
        for x in picked_out:
            st.caption(f"**{x}**: {MEANING[rev[x]]}")
    view = df[df["Outcome"].isin(chosen)]
    if text.strip():
        needle = text.strip().lower()
        hay = view[["Machine", "Model", "Customer", "Dealer", "Outcome", "Reason", "Offer", "Rules", "Evidence"]] \
            .astype(str).agg(" | ".join, axis=1).str.lower()
        view = view[hay.str.contains(needle, regex=False)]
    st.caption(f"Showing **{len(view)}** of {len(df)} machines.")

    shown = view.drop(columns=["Group", "_outcome"]).reset_index(drop=True)
    event = st.dataframe(
        shown, hide_index=True, on_select="rerun", selection_mode="single-row", key="mv-table",
        column_config={
            "Machine": st.column_config.TextColumn(width="small", pinned=True),
            "Outcome": st.column_config.TextColumn(width="medium"),
            "Reason": st.column_config.TextColumn(width="large"),
            "Offer": st.column_config.TextColumn(width="small"),
            "Rules": st.column_config.TextColumn(width="medium"),
            "Evidence": st.column_config.TextColumn(width="medium"),
        })
    st.download_button("Download this view (CSV)", shown.to_csv(index=False).encode("utf-8"),
                       "machines_view.csv", "text/csv")

    # ------------------------------------------------------------ drill-down
    picked = event.selection.rows if event and event.selection else []
    if not picked:
        st.caption("Select a row above to see the rules and evidence behind that decision.")
    else:
        aid = shown.iloc[picked[0]]["Machine"]
        res = r.results[aid]
        with st.container(border=True):
            st.markdown(f"### {aid} · {shown.iloc[picked[0]]['Model']} · {shown.iloc[picked[0]]['Customer']}")
            st.markdown(f"**Overall outcome:** {LABEL.get(res.outcome, (res.outcome,))[0]}")
            st.caption(MEANING.get(res.outcome, ""))
            for d in res.decisions:
                icon = LABEL.get(d.outcome, (d.outcome,))[0]
                with st.expander(f"{d.subsystem} → {icon}: {d.reason or 'no qualifying evidence'}",
                                 expanded=len(res.decisions) == 1):
                    st.caption(f"{d.outcome}: {MEANING.get(d.outcome, '')}")
                    if d.signal_ids:
                        st.markdown("**Evidence:** " + ", ".join(d.signal_ids))
                    if d.offer_id:
                        st.markdown(f"**Offer:** {d.offer_id} · score {d.score} ({d.band})")
                    st.dataframe(pd.DataFrame([{"": RULE_ICON.get(x.result, ""), "Rule": x.rule_id,
                                                "Result": x.result.title(), "Why": x.reason}
                                               for x in d.rule_results]),
                                 hide_index=True, column_config={"Why": st.column_config.TextColumn(width="large")})
            if res.outcome == "LEAD":
                st.info("This machine has a lead. Open **Lead detail and approval** to review and decide.")

    # ------------------------------------------------------------ distribution
    with st.expander("Outcome distribution"):
        st.caption("Ordered as the engine prioritises outcomes: leads first, then items needing a person, then handled, then not pursued.")
        st.altair_chart(outcome_chart(df["_outcome"]))
