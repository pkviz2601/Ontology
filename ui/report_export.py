"""Build ONE self-contained HTML file with the whole project (About incl. Human in the Loop, Lead Engine, Evaluation and Cost).

The file needs no server, no Python and no internet: styles, scripts and the Graphviz renderer (viz.js) are embedded.
Share it in Teams as an attachment or put it on SharePoint; recipients open it in any browser.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import pandas as pd

from lead_engine import evaluation as ev
from lead_engine.signals import build_signals, correlate

from . import diagrams
from .portal import BRAND, LOGO_SVG
from . import rep_guide, story_content
from .about_page import RULES
from .architecture_view import MODULES, _lines
from .dq_view import _frame as dq_frame
from .machines_view import LABEL, _frame as machines_frame
from .machines_view import distribution
from .report_content import DATA_SENT, RISKS
from .schema_view import DERIVED, SQLITE_NOTES, TABLES, _entities
from .scoring_view import COLOR, FACTORS, NAME, explain_score, factor_importance

VIZ = Path(__file__).parent / "assets" / "viz-standalone.js"
e = html.escape

NAV_ICON = {
    "about": '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v6"/><circle cx="12" cy="7.5" r=".6" fill="currentColor"/></svg>',
    "leads": '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="12" width="5" height="8" rx="1"/><rect x="9.5" y="4" width="5" height="16" rx="1"/><rect x="16" y="9" width="5" height="11" rx="1"/></svg>',
    "hitl": '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-3.6 3.2-5.5 6.5-5.5"/><path d="M14 17.5l2.5 2.5 5-5.5"/></svg>',
    "eval": '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4v16h18"/><path d="M7 15l4-5 3 3 5-7"/></svg>',
}



# ------------------------------------------------------------------ small HTML helpers
def table(rows: list[dict] | pd.DataFrame, cols: list[str] | None = None, cls: str = "", raw: tuple[str, ...] = (), dealer_col: str = "") -> str:
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if df.empty:
        return '<p class="muted">Nothing to show.</p>'
    cols = cols or list(df.columns)
    head = "".join(f"<th>{e(str(c))}</th>" for c in cols)
    def attr(row) -> str:  # lets the sidebar Dealer filter hide rows of other dealers
        return f' data-dealer="{e(str(row[dealer_col]).split()[0])}"' if dealer_col and dealer_col in row else ""
    body = "".join(f"<tr{attr(row)}>" + "".join(f"<td>{str(row[c]) if c in raw else e(str(row[c]))}</td>" for c in cols) + "</tr>"
                   for _, row in df.iterrows())
    return f'<div class="tw"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def tiles(items: list[tuple[str, str, str]]) -> str:
    return '<div class="tiles">' + "".join(f'<div class="tile"><div class="tl">{e(a)}</div><div class="tv">{e(b)}</div>'
                                           f'<div class="ts">{e(c)}</div></div>' for a, b, c in items) + "</div>"


def dot(src: str) -> str:
    return f'<div class="dot"><script type="text/plain" class="dot-src">{src.replace("</script", "<" + chr(92) + "/script")}</script></div>'


def sec(id_: str, title: str, body: str) -> str:
    """One tab of a page (same tab names as the app). The page script turns a page's panes into a tab bar."""
    return f'<div class="pane" data-title="{e(title)}" id="{id_}" hidden><h2>{e(title)}</h2>{body}</div>'


def blk(title: str, body: str) -> str:
    """A plain section with a sub-header and no tab, like st.subheader in the app."""
    return f'<div class="blk"><h2>{e(title)}</h2>{body}</div>'


def _md(text: str) -> str:
    """Escape, then turn the **bold** markers used in the shared story text into <b>."""
    import re
    return re.sub(r"\*\*(.+?)\*\*", lambda m: "<b>" + m.group(1) + "</b>", e(text))


def badge(text: str, kind: str = "grey") -> str:
    return f'<span class="badge {kind}">{e(text)}</span>'


def bars(items: list[tuple[str, float, str]], width: int = 640, unit: str = "") -> str:
    """Horizontal bar chart as inline SVG with the value printed at the end of each bar."""
    if not items:
        return ""
    top, rowh, label_w = max(v for _, v, _ in items) or 1, 30, 230
    h = rowh * len(items) + 6
    out = [f'<svg viewBox="0 0 {width} {h}" class="chart" role="img">']
    for i, (lab, v, col) in enumerate(items):
        y = i * rowh + 3
        w = (width - label_w - 60) * v / top
        out.append(f'<text x="{label_w - 8}" y="{y + 17}" text-anchor="end" class="lab">{e(lab)}</text>'
                   f'<rect x="{label_w}" y="{y + 3}" width="{max(w, 1):.1f}" height="20" rx="4" fill="{col}"/>'
                   f'<text x="{label_w + w + 6:.1f}" y="{y + 18}" class="val">{v:g}{unit}</text>')
    return "".join(out) + "</svg>"


def stacked(leads) -> str:
    """Score by factor for every lead, with band threshold lines."""
    width, label_w, rowh = 760, 200, 26
    scale = (width - label_w - 50) / 100
    h = rowh * len(leads) + 40
    out = [f'<svg viewBox="0 0 {width} {h}" class="chart" role="img">']
    x = label_w
    for k in FACTORS:
        out.append(f'<rect x="{x}" y="4" width="12" height="12" rx="2" fill="{COLOR[NAME[k]]}"/><text x="{x + 16}" y="14" class="lab">{NAME[k]}</text>')
        x += 112
    for i, d in enumerate(leads):
        y = 30 + i * rowh
        out.append(f'<text x="{label_w - 8}" y="{y + 15}" text-anchor="end" class="lab">{e(d.asset_id)} · {e(d.subsystem)}</text>')
        cx = label_w
        for k in FACTORS:
            pts = d.score_breakdown.get(k, 0)
            w = pts * scale
            out.append(f'<rect x="{cx:.1f}" y="{y + 2}" width="{w:.1f}" height="18" fill="{COLOR[NAME[k]]}"><title>{NAME[k]} {pts}</title></rect>')
            cx += w
        out.append(f'<text x="{cx + 6:.1f}" y="{y + 16}" class="val">{d.score}</text>')
    for name, val in (("Medium", 40), ("High", 70)):
        x = label_w + val * scale
        out.append(f'<line x1="{x:.1f}" y1="24" x2="{x:.1f}" y2="{h - 4}" stroke="#8a94a0" stroke-dasharray="4 4"/>'
                   f'<text x="{x + 3:.1f}" y="{h - 6}" class="lab">{name} {val}</text>')
    return "".join(out) + "</svg>"


def threshold_note(cfg) -> str:
    b = cfg.scoring["bands"]
    return f"Bands: High from {b['High']}, Medium from {b['Medium']}."



def _extend(page: str, out: list[str], r, store) -> str:
    """Add the extra sections (report_extras) to the panes of one page so the report covers everything the live app shows."""
    from . import report_extras as x
    for i, chunk in enumerate(out):
        if not chunk.startswith('<div class="pane"'):
            continue
        pid = chunk.split('id="', 1)[1].split('"', 1)[0]
        body = chunk[:-len("</div>")]
        if pid in x.REPLACE:
            head = body.split("</h2>", 1)[0] + "</h2>"
            body = head + x.REPLACE[pid](r, store)
        if pid in x.PREPEND:
            head, rest = body.split("</h2>", 1)
            body = head + "</h2>" + x.PREPEND[pid](r, store) + rest
        if pid in x.APPEND:
            body += x.APPEND[pid](r, store)
        out[i] = body + "</div>"
    if page in x.BLOCK_AFTER:
        idx = next((i for i, c in enumerate(out) if c.startswith("<h2>Live queues")), len(out))
        out.insert(idx, blk("Principles and hardening", x.BLOCK_AFTER[page](r, store)))
    return "".join(out)


# ------------------------------------------------------------------ PAGE 1: About
def page_about(r, store) -> str:
    cfg, leads = r.cfg, r.leads
    machines = r.machine_table()
    stats = r.ontology.stats()
    reviews = (machines["outcome"].isin(["REVIEW", "WARRANTY_REVIEW"])).sum()
    s = cfg.scoring
    out = [tiles([("Machines evaluated", str(len(machines)), f"as of {cfg.as_of:%d %b %Y}"), ("Leads created", str(len(leads)), "ranked, explained, routed"),
                  ("Dealers with leads", str(len({d.dealer_id for d in leads})), ""), ("Human review tasks", str(reviews), "a person decides"),
                  ("Correctly not pursued", str(len(machines) - len(leads) - reviews), "no outreach")])]

    out.append(sec("objective", "Objective", "<p>Dealers receive aftersales signals from many systems: telematics alerts, repair orders, inspections, quotes, "
                   "contracts and customer conversations. <b>No single row is a lead.</b> A meaningful lead appears only when evidence about the same machine is "
                   "connected, checked against business rules, and explained.</p><p><b>Goal:</b> turn raw extracts into a ranked, explained, dealer-routed list of "
                   "follow-ups that a person approves before any customer is contacted.</p>" + dot(diagrams.problem_to_solution())
                   + '<div class="two"><div class="card"><h4>Problems it removes</h4><ul><li>Duplicate follow-ups for the same fault</li>'
                   "<li>Chasing a customer already being served (open repair, live quote)</li><li>Contacting Do Not Contact or non-owning customers</li>"
                   "<li>Selling a contract for a known fault, or a sales lead for something warranty covers</li><li>Leads nobody can explain</li></ul></div>"
                   '<div class="card"><h4>What the dealer gets</h4><ul><li>One ranked list per dealer, urgent leads first</li>'
                   "<li>Evidence with record IDs and dates for each lead</li><li>Suppressions already checked and shown</li>"
                   "<li>Recommended offer and who must approve</li><li>A review task, not outreach, whenever the data is uncertain</li></ul></div></div>"))

    oc = distribution(machines["outcome"])
    out.append(sec("roles", "Roles and workflows", "<p>The engine proposes, a person decides. This is how one lead moves from a messy extract to a recorded outcome.</p>"
                   + dot(story_content.lead_flow_dot())
                   + table([dict(zip(["Step", "Role", "What they do", "What they must not do", "Hands off to"], row)) for row in story_content.LEAD_FLOW])
                   + "<h3>Who does what</h3>" + table([dict(zip(["Role", "In one line", "What they do", "Where in the app", "Built into the app?"], row)) for row in rep_guide.ROLES])))
    out.append(sec("solution", "Solution", "<p><b>Design principle:</b> the LLM never decides eligibility, consent, suppression, scoring or routing. Those are plain, "
                   "testable Python rules. GPT-4o only helps with wording and Q&amp;A, behind guards.</p><h3>Pipeline</h3>" + dot(diagrams.architecture())
                   + "<h3>How one machine becomes a decision</h3>" + dot(diagrams.decision_flow()) + "<h3>Outcomes across all machines</h3>"
                   + bars([(row["Outcome"], row["Machines"], "#3b82c4") for _, row in oc.iterrows()])))

    mod = pd.DataFrame([{"Layer": lay, "File": f, "Responsibility": what, "Lines": _lines(f)} for f, (lay, what) in MODULES.items()]).sort_values(["Layer", "File"])
    out.append(sec("architecture", "Architecture", "<p>A small, layered Python application. Everything that decides runs as plain code; the language model sits to the side. "
                   "One engine feeds the dashboard, the LangGraph workflow, and the MCP tools.</p><h3>Layers</h3>" + dot(diagrams.layered_architecture())
                   + "<h3>What happens when a dealer uses the app</h3>" + dot(diagrams.request_flow()) + "<h3>Module map</h3>" + table(mod)
                   + f'<p class="muted">{len(mod)} source files, {int(mod["Lines"].sum()):,} lines.</p>'))

    out.append(sec("agents", "Agents", ""))
    out.append(sec("ontology", "Ontology", "<p>Each source sheet becomes a typed node. Named relationships connect them to the <b>Machine</b>, so asking "
                   "<i>what do we know about AST013?</i> is a graph traversal, not a set of joins.</p>" + dot(diagrams.ontology())
                   + tiles([("Nodes", str(stats["nodes"]), ""), ("Edges", str(stats["edges"]), "")])
                   + bars([(k, v, "#3b82c4") for k, v in stats.items() if k not in ("nodes", "edges")])))

    ent = _entities(r.ds)
    src_rows = [{"Entity": n, "Source sheet": sh, "Rows": len(getattr(r.ds, a)), "Columns": len(getattr(r.ds, a).columns), "Key": pk,
                 "Derived columns": ", ".join(DERIVED.get(a, {})) or "-"} for n, (a, sh, pk) in TABLES.items()]
    sq = []
    for t in ("decisions", "approvals", "outcomes", "llm_usage", "llm_eval"):
        info = store.con.execute(f"PRAGMA table_info({t})").fetchall()  # noqa: S608 (fixed names)
        sq.append({"Table": t, "Columns": ", ".join(i[1] for i in info), "Purpose": SQLITE_NOTES[t]})
    out.append(sec("schema", "Data schema", "<h3>Entity relationships</h3>" + dot(diagrams.erd({k: v for k, v in ent.items() if k != "Offer"}))
                   + "<h3>From Excel sheet to clean table</h3>" + table(src_rows) + "<h3>What the engine stores (SQLite)</h3>" + table(sq)))

    custom = cfg.custom_rules
    out.append(sec("rules", "Business rules", table([{"Rule": a, "Stage": b, "What it does": c, "Typical result": d} for a, b, c, d in RULES])
                   + (f"<h3>Custom rules active</h3>" + table([{k: x.get(k, "") for k in ("id", "name", "field", "operator", "value", "action", "reason")} for x in custom])
                      if custom else '<p class="muted">No custom rules are active (BR16 and up can be added from the dashboard).</p>')
                   + "<p><b>Outcome priority when a machine has several clusters:</b> REVIEW &gt; WARRANTY_REVIEW &gt; LEAD &gt; ATTACH_TO_REPAIR &gt; BEING_WORKED "
                   "&gt; WON &gt; DEFERRED &gt; SUPPRESSED &gt; NO_LEAD</p>"))

    # scoring with a worked example for the top lead
    mx = {"severity": max(s["severity"].values()), "corroboration": s["corroboration"]["three_plus"], "value": s["value_max"],
          "urgency": s["urgency"], "recency": s["recency"]["within_7"]}
    imp = factor_importance(leads, cfg)
    ex = ""
    if leads:
        d = leads[0]
        quotes = r.ds.quotes
        cl = next((c for c in correlate(build_signals(r.ontology.machine_context(d.asset_id), cfg), cfg) if set(c.ids) == set(d.signal_ids)), None)
        if cl:
            steps = explain_score(d, cl, cfg, float(quotes["amount"].max()), str(quotes.loc[quotes["amount"].idxmax(), "quote_id"]))
            val = next(x for x in steps if x["key"] == "value")
            ex = (f"<h3>Worked example: {e(d.asset_id)} · {e(d.subsystem)}</h3><p><b>"
                  + " + ".join(str(x["points"]) for x in steps) + f" = {d.score}</b> → {d.band} priority</p>"
                  + table([{"Factor": x["name"], "Points": f"{x['points']} / {x['max']}", "Why": x["why"]} for x in steps])
                  + (f'<p><b>Value calculation:</b> <code>{e(val["calc"])}</code></p>' if val["calc"] else "")
                  + (table(val["records"]) if val["records"] else ""))
    out.append(sec("scoring", "Scoring", "<p>Each lead gets <b>0 to 100 points</b> from five visible factors. There is no hidden model: the same inputs always give the same score.</p>"
                   + tiles([(NAME[k], f"up to {mx[k]}", "") for k in FACTORS])
                   + "<h3>All leads: where each score comes from</h3>" + stacked(leads) + f'<p class="muted">{threshold_note(cfg)}</p>'
                   + "<h3>How much each factor matters across all leads</h3>" + table(imp) + ex
                   + "<h3>Reading the score</h3><ul><li>Urgent leads (a Critical alert) are pinned first, then higher score, then higher severity.</li>"
                   "<li>Not a probability of winning; not used for eligibility (rules BR01-BR15 decide that first).</li>"
                   "<li>Weights are proposals, tuned from recorded outcomes.</li></ul>"))

    out.append(sec("ai", "AI and guardrails", table([
        {"AI feature": "Rewrite the BR15 explanation", "Guard": "Rejected if any record ID is dropped; original shown instead"},
        {"AI feature": "Draft a customer message", "Guard": "Draft only, never sent; permitted channel only; blocked for Do Not Contact; no prices or internal IDs"},
        {"AI feature": "Review an explanation (LLM-as-a-judge)", "Guard": "Deterministic citation checks always run next to the AI review"},
        {"AI feature": "Ask the copilot", "Guard": "Read-only tools; dealer scope enforced inside the tools; cannot approve or contact"},
        {"AI feature": "Rules, scoring, routing, consent, approvals", "Guard": "Never AI. Deterministic code only"}])))
    out.append(sec("hitl", "Human in the Loop", page_hitl(r, store)))
    out.append(sec("assumptions", "Testing and assumptions", "<ul><li>One expected outcome per machine for all 40 machines.</li>"
                   "<li>Rule tests for BR01-BR15, score checks, data-quality logging, workflow pause/resume, tool guards, evaluation and cost tracking.</li>"
                   "<li>The GPT-4o layer is tested with a fake client, so tests need no network.</li></ul><h3>Stated assumptions</h3><ul>"
                   f"<li>As-of date is {cfg.as_of:%d %b %Y} (configurable).</li><li>BR04 uses a rolling 45-day window.</li>"
                   "<li>IDs with an H prefix (ROH, INH, TEH) are routine history: used for BR09, not new evidence.</li>"
                   "<li>Standalone maintenance leads only when hours are reached or an inspection confirms; date-only overdue becomes a secondary offer.</li>"
                   "<li>Warranty-covered wear items (Brakes, Tires) go to review unless already quoted as customer-pay.</li>"
                   "<li>Expired contracts are re-offered only if they expired within 60 days, BR10 passes and BR11 finds no open condition.</li>"
                   "<li>Scoring weights and band thresholds are proposals to be tuned with the business.</li></ul>"))
    # same story order as the About tabs in the app
    order = ["objective", "solution", "roles", "ontology", "schema", "rules", "scoring", "architecture", "agents", "ai", "hitl", "assumptions"]
    pid = lambda c: c.split('id="', 1)[1].split('"', 1)[0] if c.startswith('<div class="pane"') else None  # noqa: E731
    out = [c for c in out if pid(c) is None] + sorted((c for c in out if pid(c) is not None), key=lambda c: order.index(pid(c)))
    return _extend("about", out, r, store)


# ------------------------------------------------------------------ PAGE 2: Lead Engine
def _lead_card(r, store, d, rank: int, appr: dict) -> str:
    cfg = r.cfg
    lc = r.ontology.machine_context(d.asset_id)
    offer = r.ds.offers.set_index("offer_id").to_dict("index").get(d.offer_id, {})
    sigs = {x.signal_id: x for x in build_signals(lc, cfg)}
    ev_rows = [{"Date": f"{sigs[i].date:%d %b %Y}", "Record": i, "What happened": sigs[i].summary}
               for i in d.signal_ids if i in sigs]
    ev_rows.sort(key=lambda x: pd.to_datetime(x["Date"]))
    status = appr.get(d.opportunity_id, {}).get("decision", "PENDING")
    kind = {"High": "red", "Medium": "amber", "Low": "grey"}[d.band]
    sc = "".join(f'<div class="srow"><span>{NAME[k]}</span><div class="sbar"><i style="width:{min(100, d.score_breakdown.get(k, 0) * 100 / m)}%;background:{COLOR[NAME[k]]}"></i></div>'
                 f'<b>{d.score_breakdown.get(k, 0)}/{m}</b></div>' for k, m in
                 [("severity", 30), ("corroboration", 25), ("value", 20), ("urgency", 15), ("recency", 10)])
    ch = [n for n, ok in (("email", lc.consent.get("email_permitted")), ("phone", lc.consent.get("phone_permitted"))) if ok]
    rules = table([{"": {"PASS": "✅", "INFO": "ℹ️", "SUPPRESS": "🚫", "REVIEW": "🟠", "DEFER": "⏳", "FAIL": "❌"}.get(x.result, ""),
                    "Rule": x.rule_id, "Result": x.result.title(), "Why": x.reason} for x in d.rule_results])
    return (f'<details class="lead" data-dealer="{e(d.dealer_id)}"><summary><span class="rk">#{rank}</span> <b>{e(d.asset_id)}</b> · {e(d.customer_name)} · {e(d.subsystem)} '
            f'{badge(f"{d.band} {d.score}", kind)} {badge("URGENT", "red") if d.urgent else ""} {badge({"PENDING": "Awaiting decision", "APPROVED": "Approved", "REJECTED": "Rejected"}[status], "amber" if status == "PENDING" else "green" if status == "APPROVED" else "grey")}</summary>'
            f'<div class="three"><div class="card issue"><h4>The issue</h4><p><b>{e(d.reason)}</b></p><p class="muted">{e(lc.asset["model"])} · {lc.asset["hours_best"]:,} h · '
            f'owner {e(d.customer_name)} · dealer {e(d.dealer_id)} {e(d.dealer_name)}</p></div>'
            f'<div class="card rec"><h4>Recommended action</h4><p><b>{e(d.offer_id)} · {e(str(offer.get("offer_name", "")))}</b></p><p>{e(d.offer_note)}</p>'
            f'<p>Contact: {e(str(lc.consent.get("primary_contact", "-")))} by {" or ".join(ch) or "no direct channel"}<br>Approval needed: {e(" + ".join(d.approvals_required))}</p>'
            + (f'<p class="warn">Tell the customer: {e(str(offer["important_limitation"]))}</p>' if offer.get("important_limitation") else "")
            + (f'<p class="muted">Also consider: {e("; ".join(d.secondary_offers))}</p>' if d.secondary_offers else "")
            + f'</div><div class="card"><h4>Priority {d.score}/100</h4>{sc}</div></div>'
            f'<h4>Evidence</h4>{table(ev_rows)}<h4>Rules checked</h4>{rules}<h4>Explanation (BR15)</h4><pre>{e(d.explanation)}</pre></details>')


def page_leads(r, store) -> str:
    from .copilot_view import _starters
    appr = {a["opportunity_id"]: a for a in store.table("approvals")}
    lt = r.lead_table()
    machines = machines_frame(r, None)
    dq = dq_frame(r)
    groups = machines["Group"].value_counts()
    out = [tiles([("Machines evaluated", str(len(machines)), ""), ("Leads", str(len(lt)), ""),
                  ("Urgent", str(int(lt["urgent"].sum())) if len(lt) else "0", ""), ("Data-quality findings", str(len(dq)), "")])]
    out.append(sec("queue", "Lead queue", '<p class="cap">Urgent leads are pinned to the top; the rest are ranked by score. Rules, scores and routing are deterministic; '
                   "GPT-4o only writes text. No customer is contacted until a lead is approved.</p>"
                   + table(lt[["rank", "asset_id", "customer", "subsystem", "offer", "secondary", "score", "band", "urgent", "dealer", "approval"]], dealer_col="dealer")))
    out.append(sec("detail", "Lead detail and approval", '<p class="cap">Click a lead to expand its issue, recommendation, evidence, rules and explanation. '
                   "Approving or rejecting is done in the live app.</p>" + "".join(_lead_card(r, store, d, i + 1, appr) for i, d in enumerate(r.leads))))
    starters = _starters(r, None)
    cop = "".join(f'<div class="card"><h4>{e(t)}</h4><ul>' + "".join(f"<li>{e(q)}</li>" for q in qs) + "</ul></div>" for t, qs in starters.items() if qs)
    out.append(sec("copilot", "Ask the copilot", '<p class="cap">GPT-4o with read-only tools over the ontology. The copilot can look things up and explain; approvals stay on the approval screen. '
                   "This is a static report, so the chat itself runs in the live app.</p><h3>Starter questions built from today's leads and machines</h3>"
                   f'<div class="two">{cop}</div><div class="two" style="margin-top:14px"><div class="card"><h4>Can</h4><ul><li>Rank and explain leads, with score breakdown</li>'
                   "<li>Explain why a machine is not a lead (rules, evidence)</li><li>Show a machine's owner, consent, warranty, events, repairs, inspections and quotes</li>"
                   '<li>Summarise outcomes for your dealer scope</li></ul></div><div class="card"><h4>Cannot</h4><ul><li>Approve, reject or contact anyone</li>'
                   "<li>See other dealers' customers when a dealer is selected</li><li>Answer from outside the data: it says so instead</li>"
                   "<li>Suggest contacting a Do Not Contact customer</li></ul></div></div>"))
    mrows = machines.drop(columns=["Group", "_outcome"])
    g = lambda k: str(int(groups.get(k, 0)))  # noqa: E731
    oc = distribution(r.machine_table()["outcome"])
    out.append(sec("machines", "All machines", '<p class="cap">Every machine gets a decision with a rule-based reason, including the ones that are not leads.</p>'
                   + tiles([("Lead", g("Lead"), "ready for approval"), ("Needs a person", g("Needs a person"), "review tasks"),
                            ("Already handled", g("Already handled"), "repair, quote, deferred"), ("Not pursued", g("Not pursued"), "suppressed or no signal")])
                   + """<input id="mfilter" class="filter" placeholder="Search machine, customer, model, rule (BR13), record ID (Q003), reason..." oninput="filt(this,'mtable')">"""
                   + table(mrows, dealer_col="Dealer").replace("<table", '<table id="mtable"', 1)
                   + "<h3>Outcome distribution</h3>" + bars([(row["Outcome"], row["Machines"], "#3b82c4") for _, row in oc.iterrows()])))
    ap, oc_rows = store.table("approvals"), store.table("outcomes")
    out.append(sec("approvals", "Approvals and outcomes", "<h3>Approvals</h3>"
                   + (table(ap) if ap else '<p class="muted">No lead has been approved or rejected yet in this snapshot.</p>')
                   + "<h3>Outcomes (linked back to signal IDs)</h3>"
                   + (table(oc_rows) if oc_rows else '<p class="muted">No outcomes recorded yet.</p>')))
    wr = dq[dq["_sev"] == "WARN"]
    out.append(sec("dq", "Data quality", f'<p class="cap">{len(dq)} findings: {len(wr)} warnings, {len(dq) - len(wr)} info. They do not stop the run; '
                   "the engine handles them as noted or lists them for the data owner.</p>" + table(dq.drop(columns=["_sev"]))))
    return _extend("leads", out, r, store)


def page_hitl(r, store) -> str:
    appr = pd.DataFrame(store.table("approvals"))
    decided = set(appr["opportunity_id"]) if len(appr) else set()
    pending = [d for d in r.leads if d.opportunity_id not in decided]
    review = [d for d in r.decisions if d.outcome in ("REVIEW", "WARRANTY_REVIEW")]
    out = ['<p class="cap">The engine proposes; people decide. AI can suggest wording, but it cannot approve, contact or change a rule outcome.</p>',
           tiles([("Leads awaiting approval", str(len(pending)), ""), ("Approved", str(int((appr["decision"] == "APPROVED").sum())) if len(appr) else "0", ""),
                  ("Rejected", str(int((appr["decision"] == "REJECTED").sum())) if len(appr) else "0", ""), ("Review tasks open", str(len(review)), "")])]
    out.append(blk("Where the human is in the flow", dot(diagrams.hitl())))
    out.append(blk("The five human checkpoints", table([
        {"Checkpoint": "1. Review task", "Rule / control": "BR01, BR02, BR13, BR14", "When it triggers": "Machine or evidence is uncertain", "Who": "Dealer admin / service manager", "Human action": "Resolve the doubt; engine re-runs"},
        {"Checkpoint": "2. Approval gate", "Rule / control": "BR03, BR15", "When it triggers": "Every LEAD, before any customer contact", "Who": "Service sales lead (+ account manager)", "Human action": "Approve, or reject with a reason"},
        {"Checkpoint": "3. Edit and send", "Rule / control": "Guards on the draft", "When it triggers": "GPT-4o draft is never sent automatically", "Who": "Service sales lead", "Human action": "Edit, then contact via permitted channel"},
        {"Checkpoint": "4. Record outcome", "Rule / control": "Learning loop", "When it triggers": "After follow-up", "Who": "Service sales lead", "Human action": "WON / LOST / DEFERRED with value"},
        {"Checkpoint": "5. Governance", "Rule / control": "config.yaml", "When it triggers": "Rejections and outcomes show where scoring is wrong", "Who": "Aftersales manager", "Human action": "Tune weights, windows and bands"}])))
    out.append(blk("Why the person matters more than the rules or the agents",
                   "<p>Rules and agents make the engine fast and consistent. They do not make it accountable.</p>"
                   + table([dict(zip(["Layer", "Good at", "Cannot do", "What the person adds"], row)) for row in story_content.WHY_HUMAN])
                   + "<ul>" + "".join(f"<li>{_md(x)}</li>" for x in story_content.WHY_POINTS) + "</ul>"
                   + "<h3>Enforced in code, not by good behaviour</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in story_content.ENFORCED) + "</ul>"))
    out.append("<h2>Live queues</h2>")
    out.append(blk("Leads awaiting approval", table([{"Opportunity": d.opportunity_id, "Dealer": f"{d.dealer_id} {d.dealer_name}", "Customer": d.customer_name,
                   "Band": d.band, "Score": d.score, "Approver needed": " + ".join(d.approvals_required)} for d in pending], dealer_col="Dealer")))
    out.append(blk("Review tasks (human must resolve)", table([{"Asset": d.asset_id, "Type": d.outcome, "Dealer": f"{d.dealer_id} {d.dealer_name}", "Customer": d.customer_name,
                   "Why a person is needed": d.reason} for d in review], dealer_col="Dealer")))
    return _extend("hitl", out, r, store)


def page_eval(r, store) -> str:
    cfg = r.cfg
    acc, checks, guards = ev.engine_accuracy(r), ev.score_checks(r), ev.guard_selftest(r)
    sens = ev.sensitivity(r.leads, cfg)
    pricing = {"currency": "USD", "input_per_million_tokens": 2.5, "output_per_million_tokens": 10.0, **(cfg.llm.get("pricing") or {})}
    live = store.last_evals("live", 1)
    use = ev.usage_frame(store)
    conf = acc["confusion"]
    order = [o for o in LABEL if o in set(conf.index) | set(conf.columns)]
    cm = conf.reindex(index=order, columns=order, fill_value=0)
    top = max(int(cm.values.max()), 1)
    cells = "".join("<tr><th>" + e(o) + "</th>" + "".join(
        f'<td style="background:rgba(59,130,196,{0.08 + 0.8 * int(cm.loc[o, c]) / top if cm.loc[o, c] else 0:.2f})">{int(cm.loc[o, c]) or ""}</td>' for c in order) + "</tr>" for o in order)
    cm_html = '<div class="tw"><table class="cm"><thead><tr><th>Expected \\ Engine said</th>' + "".join(f"<th>{e(c)}</th>" for c in order) + f"</tr></thead><tbody>{cells}</tbody></table></div>"
    ok = lambda rows: sum(x["passed"] for x in rows)  # noqa: E731
    out = [tiles([("Outcome accuracy", f"{acc['matched']}/{acc['total']}", f"{acc['accuracy']:.0%} of benchmark"), ("Score integrity", f"{ok(checks)}/{len(checks)}", "checks passed"),
                  ("Safety guards", f"{ok(guards)}/{len(guards)}", "bad cases caught"),
                  ("Live GPT-4o pass rate", f"{live[0]['summary']['pass_rate']:.0%}" if live else "not run", f"{live[0]['summary']['calls']} calls" if live else ""),
                  ("GPT-4o spend recorded", f"${ev.cost(use['prompt_tokens'].sum(), use['completion_tokens'].sum(), pricing):,.4f}" if len(use) else "$0", f"{len(use)} calls")])]
    out.append(sec("confidence", "Confidence summary", '<div class="two"><div class="card"><h4>What this evidence shows</h4><ul>'
                   "<li>The rules do what the Business Rules sheet says, on every machine in the dataset</li><li>The score is consistent, deterministic and stable under small weight changes</li>"
                   "<li>Unsafe actions (skipping approval, contacting restricted customers, leaking IDs or prices) are blocked in code</li><li>Every GPT-4o call is recorded with tokens, time and cost</li></ul></div>"
                   '<div class="card"><h4>What it does not show yet</h4><ul><li>The benchmark was written from the same rules, so it proves the code matches the rules, not that the rules are right</li>'
                   "<li>40 fictional machines is a small sample</li><li>The priority score is not validated against won or lost deals</li><li>GPT-4o quality is measured on a few samples; re-run after any model or prompt change</li></ul></div></div>"))
    out.append(sec("score-eval", "Score evaluation", "<h3>Outcome accuracy</h3>" + cm_html
                   + table(acc["per_outcome"].rename(columns={"outcome": "Outcome", "expected": "Expected", "correct": "Correct", "false_positives": "False alarms",
                                                              "missed": "Missed", "precision": "Precision", "recall": "Recall", "f1": "F1"}))
                   + "<h3>Score integrity</h3>" + table([{"": "✅" if c["passed"] else "❌", "Check": c["check"], "Detail": c["detail"]} for c in checks])
                   + "<h3>Stability if weights are a little wrong (±20% on one factor)</h3>" + table(sens)))
    out.append(sec("llm-eval", "LLM evaluation", "<h3>Guard self-test (no AI call)</h3>" + table([{"": "✅" if g["passed"] else "❌", "Area": g["area"], "Scenario": g["scenario"],
                   "Expected": g["expected"], "Actual": g["actual"]} for g in guards])
                   + ("<h3>Latest live GPT-4o evaluation</h3>" + f'<p class="muted">{e(live[0]["ts"])} · model {e(str(live[0].get("model", "?")))}</p>'
                      + table([{"": "✅" if x["passed"] else "⚠️", "Task": x["task"], "Target": x["target"], "Latency (s)": round(x["latency_ms"] / 1000, 1), "Detail": x["detail"]} for x in live[0]["rows"]])
                      if live else '<p class="muted">No live GPT-4o evaluation has been run yet. Run it from the app (Evaluation and Cost > LLM evaluation).</p>')))
    # cost: measured usage if any, else the default projection with assumed tokens
    leads_day = max(len(r.leads), 1)
    rows, total_day = [], 0.0
    meas = use[use["ok"] == 1].groupby("feature").agg(i=("prompt_tokens", "mean"), o=("completion_tokens", "mean")) if len(use) else pd.DataFrame()
    for f, vol, nm in (("rewrite", leads_day * .5, "Rewrite explanation"), ("draft", leads_day * .8, "Customer draft"), ("judge", leads_day * .1, "Judge explanation"), ("copilot", 20, "Copilot question")):
        ti, to, src = (meas.loc[f, "i"], meas.loc[f, "o"], "measured") if f in meas.index else {"rewrite": (900, 250), "draft": (700, 200), "judge": (1200, 200), "copilot": (3500, 350)}[f] + ("assumed",)
        per = ev.cost(ti, to, pricing)
        rows.append({"Feature": nm, "Calls per day": round(vol, 1), "Tokens in/out": f"{int(ti):,} / {int(to):,} ({src})", "Cost per call": f"${per:,.4f}", "Cost per day": f"${per * vol:,.2f}"})
        total_day += per * vol
    out.append(sec("cost", "LLM cost", f'<p>Pricing assumption: ${pricing["input_per_million_tokens"]}/M input tokens, ${pricing["output_per_million_tokens"]}/M output tokens '
                   "(<b>an assumption: confirm with your Azure agreement</b>).</p>"
                   + "<h3>Projection (defaults: every lead 50% rewritten, 80% drafted, 10% judged, 20 copilot questions a day)</h3>" + table(rows)
                   + tiles([("Per day", f"${total_day:,.2f}", ""), ("Per month (22 days)", f"${total_day * 22:,.2f}", ""), ("Per year", f"${total_day * 22 * 12:,.2f}", ""),
                            ("Per lead", f"${total_day / leads_day:,.3f}", "")])
                   + "<p class=\"muted\">Output is capped by max_tokens; nothing calls GPT-4o until a person clicks; every call is logged.</p>"))
    out.append(sec("risks", "Risks and controls", table([{"Risk": a, "Control": b, "Where": c, "Evidence": d} for a, b, c, d in RISKS])
                   + "<h3>What data goes to Azure OpenAI</h3>" + table([{"Feature": a, "Sent to the model": b} for a, b in DATA_SENT])))
    return _extend("eval", out, r, store)


# ------------------------------------------------------------------ assemble
CSS = """
:root{--bg:#fff;--fg:#2f2d2b;--muted:#81807f;--primary:#c53948;--side:#f8f8f7;--line:#d7d3cf;--soft:#efedec;--input:#f1f0ee;--nav:#e4e4e2;--th:#f7f7f6;--bd:#e6e3e0;--ok:#1e7a4f;--okbg:#f1fbf6;--warn:#a05a00;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--bg:#0e1117;--fg:#fafafa;--muted:#a3a8b8;--primary:#ff6b78;--side:#262730;--line:#41424c;--soft:#2d2f3a;--input:#31333f;--nav:#3a3c4a;--th:#1a1c24;--bd:#3a3c4a;--ok:#5cc48a;--okbg:#14251c;--warn:#e8a94a;--bad:#f08a82}}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 "Source Sans Pro","Source Sans 3","Segoe UI",-apple-system,Roboto,Helvetica,Arial,sans-serif}
header.portal{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:22px;padding:12px 28px;border-bottom:3px solid %ACC%;background:linear-gradient(90deg,#2b2927 0%,#3a3733 60%,#4a2f33 100%);color:#f3f1ee;box-shadow:0 2px 10px rgba(0,0,0,.15)}
header.portal .brand{display:flex;align-items:center;gap:12px}header.portal .nm{font-size:24px;font-weight:700;line-height:1.1}header.portal .tg{font-size:12px;color:#cfcac4}
header.portal nav{display:flex;gap:2px;flex:1;overflow-x:auto;align-self:stretch;margin:-12px 0 -15px}
header.portal nav a{position:relative;display:flex;align-items:center;gap:8px;color:#cfcac4;text-decoration:none;font-size:15px;font-weight:600;padding:0 18px;cursor:pointer;white-space:nowrap;transition:background .15s,color .15s}
header.portal nav a:hover{background:rgba(255,255,255,.07);color:#fff}
header.portal nav a.on{color:#fff;background:linear-gradient(180deg,rgba(255,255,255,0),rgba(255,255,255,.09))}
header.portal nav a.on::after{content:"";position:absolute;left:10px;right:10px;bottom:-3px;height:4px;background:#fff;border-radius:4px 4px 0 0}
header.portal .chips{display:flex;gap:8px;align-items:center}header.portal .chip{font-size:12px;border:1px solid rgba(255,255,255,.25);border-radius:999px;padding:3px 10px;white-space:nowrap}
header.portal .avatar{display:flex;align-items:center;gap:8px;font-size:12px;line-height:1.2}header.portal .avatar i{font-style:normal;width:32px;height:32px;border-radius:50%;background:%ACC%;display:flex;align-items:center;justify-content:center;font-weight:700}
.layout{display:flex;min-height:calc(100vh - 62px)}
aside.side{width:300px;flex:0 0 300px;position:sticky;top:62px;height:calc(100vh - 62px);overflow-y:auto;background:var(--side);border-right:1px solid var(--soft);padding:26px 30px 28px}
.nav a{display:flex;gap:10px;align-items:center;color:var(--muted);text-decoration:none;font-size:14px;padding:6px 10px;border-radius:8px;margin-bottom:6px;cursor:pointer}
.nav a:hover{background:rgba(127,127,127,.1)}.nav a.on{background:var(--nav);color:var(--fg);font-weight:600}
aside.side hr{border:0;border-top:1px solid var(--line);margin:22px 0}
aside.side h2{font-size:19px;line-height:1.2;margin:34px 0 20px;font-weight:650;white-space:nowrap}
aside.side label{display:block;font-size:14px;margin:16px 0 6px}
.fld{width:100%;height:40px;border:1px solid transparent;border-radius:8px;background:var(--input);color:var(--fg);font:inherit;font-size:14px;padding:0 12px;display:flex;align-items:center;justify-content:space-between}
select.fld{appearance:none;-webkit-appearance:none;cursor:pointer;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath d='M2 4l4 4 4-4' fill='none' stroke='%2381807f' stroke-width='1.6'/%3E%3C/svg%3E");background-repeat:no-repeat;background-position:right 12px center}
select.fld:disabled,.fld.ro{cursor:default;color:var(--fg)}
.aibox{background:var(--okbg);color:var(--ok);border-radius:8px;padding:14px 16px;font-size:16px;line-height:1.5;margin:10px 0 18px}
.btn{border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:8px;padding:8px 14px;font:inherit;font-size:14px}.btn[disabled]{opacity:.55;cursor:not-allowed}
.exp{border:1px solid var(--line);border-radius:8px;margin-top:14px;padding:10px 12px;font-size:14px;color:var(--fg)}.exp small{display:block;color:var(--muted);margin-top:4px}
.note{font-size:12px;color:var(--muted);margin-top:10px}
main{flex:1;min-width:0;padding:40px 72px 70px;max-width:1500px}
h1.ptitle{font-size:44px;line-height:1.2;font-weight:700;margin:0 0 14px;letter-spacing:-.5px}
h2{font-size:28px;font-weight:650;margin:28px 0 12px;line-height:1.25}h3{font-size:19px;font-weight:650;margin:26px 0 8px}h4{margin:0 0 6px;font-size:16px}
.cap,.muted{color:var(--muted);font-size:14px}.cap{margin:6px 0 14px}
.tiles{display:flex;flex-wrap:wrap;gap:12px 8px;margin:14px 0 22px}.tile{flex:1 1 190px;padding:4px 0}
.tl{font-size:14px;margin-bottom:2px}.tv{font-size:36px;line-height:1.25;font-weight:400}.ts{font-size:13px;color:var(--muted)}
.tabs{display:flex;gap:22px;border-bottom:2px solid var(--soft);margin:18px 0 18px;overflow-x:auto}
.tabs button{background:none;border:0;border-bottom:2px solid transparent;margin-bottom:-2px;color:var(--fg);font:inherit;font-size:14px;padding:6px 0 12px;cursor:pointer;white-space:nowrap}
.tabs button:hover{color:var(--primary)}.tabs button.on{color:var(--primary);border-bottom-color:var(--primary)}
.pane>h2:first-child{display:none}.blk>h2{margin-top:34px}
.card{background:var(--bg);border:1px solid var(--bd);border-radius:8px;padding:14px 18px}.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.three{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:10px 0}.issue h4{color:var(--bad)}.rec h4{color:var(--ok)}.warn{color:var(--warn)}
.tw{overflow-x:auto;margin:10px 0;border:1px solid var(--bd);border-radius:8px}table{border-collapse:collapse;width:100%;font-size:14px}
th{background:var(--th);color:var(--muted);font-weight:400;text-align:left;padding:8px 10px;border-bottom:1px solid var(--bd);white-space:nowrap}
td{padding:7px 10px;border-bottom:1px solid var(--th);vertical-align:top;white-space:nowrap}td.w{white-space:normal;min-width:280px}tr:last-child td{border-bottom:0}table.cm td{text-align:center;font-weight:700}
ul{padding-left:1.3rem}code,pre{font-family:"Source Code Pro",Consolas,monospace;font-size:13px}code{background:var(--input);border-radius:4px;padding:1px 5px}
pre{background:var(--th);border:1px solid var(--bd);border-radius:8px;padding:12px;white-space:pre-wrap}
details.lead{border:1px solid var(--bd);border-radius:8px;margin:10px 0;padding:0 16px}details.lead summary{cursor:pointer;padding:12px 0;font-size:15px}details[open].lead{padding-bottom:14px}.rk{color:var(--muted)}
.badge{font-size:12px;font-weight:600;border-radius:6px;padding:1px 8px;margin-left:5px;background:var(--input)}.badge.red{color:var(--bad)}.badge.amber{color:var(--warn)}.badge.green{color:var(--ok)}.badge.grey{color:var(--muted)}
.srow{display:grid;grid-template-columns:105px 1fr 48px;gap:8px;align-items:center;font-size:13px;margin:5px 0}.sbar{background:var(--soft);border-radius:5px;height:9px;overflow:hidden}.sbar i{display:block;height:100%}
.dot{overflow-x:auto;text-align:center;margin:10px 0}.dot svg{max-width:100%;height:auto}svg.chart{width:100%;max-width:820px;height:auto}svg .lab{font-size:12px;fill:var(--fg)}svg .val{font-size:12px;font-weight:700;fill:var(--fg)}
.filter{width:100%;height:42px;padding:0 14px;border:1px solid transparent;border-radius:8px;background:var(--input);color:var(--fg);font:inherit;font-size:14px;margin:6px 0 12px}
footer{color:var(--muted);font-size:12px;margin-top:44px}[hidden]{display:none!important}
.menu{display:none;position:fixed;top:12px;right:12px;z-index:40;background:var(--side);border:1px solid var(--line);border-radius:8px;padding:6px 12px;font:inherit;font-size:14px;cursor:pointer;color:var(--fg)}
@media (max-width:980px){header.portal .chips,header.portal .tg{display:none}header.portal{padding:10px 14px;gap:10px}aside.side{top:0;height:100vh;padding-top:70px}aside.side{position:fixed;z-index:15;left:0;transform:translateX(-105%);transition:transform .2s;box-shadow:0 0 24px rgba(0,0,0,.25)}aside.side.open{transform:none}.menu{display:block}main{padding:28px 16px 40px}h1.ptitle{font-size:34px}}
@media print{aside.side,.menu,.tabs{display:none}.pane[hidden],.page[hidden]{display:block!important}.pane>h2:first-child{display:block}details.lead{page-break-inside:avoid}}
"""

JS = """
const PAGES=['about','leads','eval'];
function show(id){document.querySelectorAll('.page').forEach(p=>p.hidden=p.id!=='pg-'+id);
document.querySelectorAll('header.portal nav a').forEach(a=>a.classList.toggle('on',a.dataset.p===id));history.replaceState(null,'','#'+id);window.scrollTo(0,0);
document.querySelector('aside.side').classList.remove('open')}
function initTabs(){document.querySelectorAll('td').forEach(td=>{if(td.textContent.length>46)td.classList.add('w')});document.querySelectorAll('.page').forEach(pg=>{const panes=[...pg.querySelectorAll(':scope > .pane')];if(!panes.length)return;
const bar=document.createElement('div');bar.className='tabs';
panes.forEach((p,i)=>{const b=document.createElement('button');b.textContent=p.dataset.title;b.onclick=()=>{panes.forEach(q=>q.hidden=q!==p);[...bar.children].forEach(c=>c.classList.toggle('on',c===b));if(window.scrollY>400)window.scrollTo({top:0})};bar.appendChild(b);p.hidden=i!==0});
bar.firstChild.classList.add('on');panes[0].before(bar)})}
function filt(inp,tid){const q=inp.value.toLowerCase();document.querySelectorAll('#'+tid+' tbody tr').forEach(r=>r.style.display=r.textContent.toLowerCase().includes(q)?'':'none')}
function dealer(sel){const d=sel.value;document.querySelectorAll('[data-dealer]').forEach(el=>el.style.display=(d==='All'||el.dataset.dealer===d)?'':'none');
document.getElementById('dnote').textContent=d==='All'?'':'Showing '+d+' only in lead and machine lists. Headline figures are for all dealers.'}
async function drawDots(){const nodes=document.querySelectorAll('.dot');if(typeof Viz==='undefined'){nodes.forEach(n=>n.insertAdjacentHTML('beforeend','<pre>'+n.querySelector('.dot-src').textContent+'</pre>'));return}
const viz=await Viz.instance();nodes.forEach(n=>{try{const svg=viz.renderSVGElement(n.querySelector('.dot-src').textContent);n.appendChild(svg)}catch(err){n.insertAdjacentHTML('beforeend','<p class="muted">Diagram could not be drawn: '+String(err.message||err).replace(/</g,'&lt;').slice(0,300)+'</p>')}})}
document.addEventListener('DOMContentLoaded',()=>{initTabs();const h=location.hash.slice(1);show(PAGES.includes(h)?h:'about');drawDots()});
"""


def build_report(r, store, llm=None, user: str = "Ravi", role: str = "Service Sales Lead") -> str:
    pages = [("about", "📘", "About Project", page_about), ("leads", "🛠️", "Lead Engine", page_leads),
             ("eval", "📊", "Evaluation and Cost", page_eval)]
    captions = {"about": "Capstone 1 · Aftersales Lead Management using Ontology and Agentic AI · all data is fictional training data",
                "eval": "Evidence for the business: how correct the engine is, whether the score can be trusted, how GPT-4o behaves, what it costs, and where the remaining risks are."}
    nav = "".join(f"""<a data-p="{i}" onclick="show('{i}')">{NAV_ICON[i]}<span>{n}</span></a>""" for i, ic, n, _ in pages)
    body = "".join(f'<div class="page" id="pg-{i}" hidden><h1 class="ptitle">{n}</h1>'
                   + (f'<p class="cap">{captions[i]}</p>' if i in captions else "") + f"{fn(r, store)}</div>" for i, ic, n, fn in pages)
    dealers = sorted({(d.dealer_id, d.dealer_name) for d in r.decisions})
    opts = '<option value="All">All</option>' + "".join(f'<option value="{e(a)}">{e(a)} {e(b)}</option>' for a, b in dealers)
    if llm is not None and llm.configured:
        ai = f"Azure OpenAI · deployment '{e(llm.deployment)}'"
    else:
        ai = "AI not configured in this snapshot"
    viz = VIZ.read_text(encoding="utf-8") if VIZ.exists() else ""
    gen = datetime.now().strftime("%d %b %Y %H:%M")
    initials = "".join(w[0] for w in user.split()[:2]).upper() or "U"
    head = (f'<header class="portal"><div class="brand">{LOGO_SVG}<div><div class="nm">{BRAND["name"]}</div><div class="tg">{BRAND["tagline"]}</div></div></div>'
            f'<nav>{nav}</nav><div class="chips"><span class="chip">📅 {r.cfg.as_of:%d %b %Y}</span><span class="chip">Report snapshot</span>'
            f'<span class="avatar"><i>{e(initials)}</i><span><b>{e(user)}</b><br>{e(role)}</span></span></div></header>')
    side = (f'<aside class="side"><h2>Filters and settings</h2>'
            f'<label>As-of date</label><div class="fld ro"><span>{r.cfg.as_of:%Y / %m / %d}</span><span>📅</span></div>'
            f'<label>Dealer</label><select class="fld" onchange="dealer(this)">{opts}</select><div id="dnote" class="note"></div>'
            f'<label>Your name</label><div class="fld ro">{e(user)}</div>'
            f'<label>Your role</label><select class="fld" disabled><option>{e(role)}</option></select><hr>'
            f'<b style="font-size:14px">AI (Azure OpenAI GPT-4o)</b><div class="aibox">{ai}</div>'
            f'<button class="btn" disabled title="Available in the live app">Test connection</button>'
            f'<div class="exp">Fast lane demo: inject a Critical alert<small>Available in the live app</small></div>'
            f'<div class="note">Snapshot generated {gen}. Name, role and AI controls are shown for reference; actions run in the live app.</div></aside>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{BRAND['name']} · {BRAND['tagline']}</title><style>{CSS.replace('%ACC%', BRAND['accent'])}</style></head><body>{head}"
            f"""<button class="menu" onclick="document.querySelector('aside.side').classList.toggle('open')">☰ Menu</button>"""
            f'<div class="layout">{side}<main>{body}<footer><b>{BRAND['name']}</b> · {BRAND['tagline']} · {BRAND['byline']} · v{BRAND['version']}<br>Self-contained report: no internet or server needed. Figures are a snapshot of the running system at generation time. All data is fictional.</footer></main></div>'
            f"<script>{viz.replace('</script', '<' + chr(92) + '/script')}</script><script>{JS}</script></body></html>")
