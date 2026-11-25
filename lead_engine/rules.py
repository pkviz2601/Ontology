"""Step 5: BR01-BR15 as deterministic, testable functions.

Machine-level gates run first (ownership, status, consent, dealer). Each cluster then goes
through open-work, quote, strength, warranty and offer rules. The LLM never decides here.
"""
from __future__ import annotations

import pandas as pd

from .config import Config
from .models import Cluster, RuleResult
from .ontology import MachineContext

MEDIUM = 2
CRITICAL = 4


# ----------------------------------------------------------------------------- machine gates
def machine_gates(ctx: MachineContext, ontology_customer_dealer: str) -> tuple[str | None, list[RuleResult]]:
    """Return (blocking outcome or None, rule results). Order matters: consent, status, ownership, dealer."""
    a, consent = ctx.asset, ctx.consent
    rr: list[RuleResult] = []
    outcome = None

    restriction = consent["restriction"]
    if restriction == "DO_NOT_CONTACT":
        rr.append(RuleResult("BR03", "SUPPRESS", f"{a['customer_id']} is Do Not Contact ({consent['notes']})"))
        outcome = "SUPPRESSED"
    elif restriction == "ACCOUNT_MANAGER_ONLY":
        rr.append(RuleResult("BR03", "INFO", "Account Manager Only: account-manager approval required before contact"))
    elif restriction in ("STANDARD", "NONE", ""):
        rr.append(RuleResult("BR03", "PASS", "Standard consent; email and phone permitted"))
    else:
        # Fail closed: an unrecognised consent value is a data problem, not permission to contact.
        rr.append(RuleResult("BR03", "REVIEW", f"Unrecognised contact restriction {restriction!r}; confirm consent before any outreach"))
        rr.append(RuleResult("BR14", "REVIEW", "Consent unclear: review task instead of outreach"))
        outcome = "REVIEW"

    if a["operational_status"] != "Operating":
        rr.append(RuleResult("BR01", "SUPPRESS", f"Machine is in {a['operational_status']}"))
        outcome = outcome or "SUPPRESSED"
    if a["ownership_status"] != "Owned":
        rr.append(RuleResult("BR01", "REVIEW", f"Ownership status is {a['ownership_status']}; confirm current owner"))
        rr.append(RuleResult("BR14", "REVIEW", "Ownership uncertain: review task instead of outreach"))
        outcome = outcome or "REVIEW"
    if a["operational_status"] == "Operating" and a["ownership_status"] == "Owned":
        rr.append(RuleResult("BR01", "PASS", "Operating and Owned"))

    if a["dealer_id"] != ontology_customer_dealer:
        rr.append(RuleResult("BR02", "REVIEW", "Asset and customer master disagree on dealer"))
        outcome = outcome or "REVIEW"
    else:
        rr.append(RuleResult("BR02", "PASS", f"Route to {a['dealer_id']} {ctx.dealer['dealer_name']}"))
    return outcome, rr


# ----------------------------------------------------------------------------- helpers
def _active(c: Cluster, min_sev: int = MEDIUM):
    return [s for s in c.of_kind("TELEMATICS") if s.status == "Active" and s.severity >= min_sev]


def _repeated(c: Cluster, cfg: Config) -> bool:
    """BR08: repeated Medium/High on distinct days within 30 days."""
    days = sorted({s.date for s in _active(c)})
    return any((days[j] - days[i]).days <= cfg.window("telematics_repeat")
               for i in range(len(days)) for j in range(i + 1, len(days)))


def _findings(c: Cluster):
    return [s for s in c.of_kind("INSPECTION") if s.status == "FINDING"]


def contract_eligible(ctx: MachineContext, cfg: Config) -> tuple[bool, str]:
    """BR10: age, hours, status, ownership, no active equivalent contract."""
    a, rules = ctx.asset, cfg.contract_rules
    active = ctx.contract is not None and ctx.contract["contract_end"] >= cfg.as_of
    checks = {
        f"age {a['age_years']:.1f} <= {rules['max_age_years']} years": a["age_years"] <= rules["max_age_years"],
        f"hours {a['hours_best']:,} <= {rules['max_hours']:,}": a["hours_best"] <= rules["max_hours"],
        "Operating": a["operational_status"] == "Operating",
        "customer-owned": a["ownership_status"] == "Owned",
        "no active contract": not active,
    }
    failed = [k for k, ok in checks.items() if not ok]
    return (not failed), ("all BR10 checks pass" if not failed else "fails: " + ", ".join(failed))


def known_open_condition(all_clusters: list[Cluster]) -> list[str]:
    """BR11: records showing an unresolved condition anywhere on the machine."""
    ids = []
    for c in all_clusters:
        ids += [s.signal_id for s in c.of_kind("REPAIR_ORDER") if s.status in ("OPEN", "DECLINED")]
        ids += [s.signal_id for s in _active(c)]
        ids += [s.signal_id for s in _findings(c) if c.subsystem not in ("General Service", "Contract")]
    return ids


# ----------------------------------------------------------------------------- cluster decision
def decide_cluster(c: Cluster, ctx: MachineContext, cfg: Config, all_clusters: list[Cluster]) -> dict:
    """Return dict(outcome, offer_id, offer_note, rule_results, reason, urgent)."""
    if c.subsystem == "Contract":
        return _decide_contract(c, ctx, cfg, all_clusters)
    if c.of_kind("MAINTENANCE_DUE") or (c.subsystem == "General Service" and not _findings(c)):
        return _decide_maintenance(c, ctx, cfg)
    return _decide_fault(c, ctx, cfg)


def _result(outcome, rr, reason, offer_id="", offer_note="", urgent=False):
    return {"outcome": outcome, "rule_results": rr, "reason": reason,
            "offer_id": offer_id, "offer_note": offer_note, "urgent": urgent}


def _decide_contract(c, ctx, cfg, all_clusters):
    rr = [RuleResult("BR04", "INFO", "Contract evidence consolidated", c.ids)]
    win = c.of_kind("CONTRACT_WINDOW")
    if not win:
        return _result("NO_LEAD", rr, "No contract window")
    w = win[0]
    if w.status == "RENEWAL":
        rr.append(RuleResult("BR12", "PASS", f"Active contract ends within {cfg.window('renewal')} days", [w.signal_id]))
        return _result("LEAD", rr, "Contract renewal window", "OFF03", "Renew Standard Care before expiry")
    ok, why = contract_eligible(ctx, cfg)
    rr.append(RuleResult("BR10", "PASS" if ok else "FAIL", why, [w.signal_id]))
    if not ok:
        return _result("NO_LEAD", rr, "Expired contract not eligible for re-offer")
    open_ids = known_open_condition(all_clusters)
    if open_ids:
        rr.append(RuleResult("BR11", "FAIL", "Known open condition must be resolved first", open_ids))
        return _result("NO_LEAD", rr, "Contract re-offer blocked by known condition (BR11)")
    rr.append(RuleResult("BR11", "PASS", "No known open condition"))
    rr.append(RuleResult("BR12", "PASS", "Expired contract re-offered because BR10 is satisfied", [w.signal_id]))
    return _result("LEAD", rr, "Recently expired contract, eligible for a new contract", "OFF03",
                   "New Standard Care contract; inspection may be required")


def _decide_maintenance(c, ctx, cfg):
    rr = []
    md = c.of_kind("MAINTENANCE_DUE")
    if not md:
        return _result("NO_LEAD", rr, "No maintenance due")
    m = md[0]

    # BR05 and BR06 apply here too. This branch used to skip both, so a General Service cluster
    # was sold as a fresh visit even when the open repair or the draft quote covering it was
    # inside that very cluster - the open repair appeared in the lead's own evidence list.
    open_ids = sorted({s.signal_id for s in c.of_kind("REPAIR_ORDER") if s.status == "OPEN"}
                      | {r["repair_order_id"] for r in ctx.repair_orders
                         if r["work_state"] == "OPEN" and r["subsystem"] == c.subsystem
                         and not r["is_baseline"]})
    if open_ids:
        rr.append(RuleResult("BR05", "SUPPRESS", "In Progress repair already covers this service", open_ids))
        return _result("ATTACH_TO_REPAIR", rr, f"Attach evidence to open repair {open_ids[0]}")
    quotes = c.of_kind("QUOTE")
    if any(q.status == "DRAFT" for q in quotes):
        rr.append(RuleResult("BR06", "SUPPRESS", "Dealer is preparing a quote (Draft)"))
        return _result("BEING_WORKED", rr, "Draft quote in progress")
    worked = [q for q in quotes if q.status == "OPEN"
              and q.attrs["days_since_followup"] <= cfg.window("quote_followup")]
    if worked:
        rr.append(RuleResult("BR06", "SUPPRESS",
                             f"Open quote followed up within {cfg.window('quote_followup')} days",
                             [q.signal_id for q in worked]))
        return _result("BEING_WORKED", rr, "Quote already being worked")

    for e in c.of_kind("ENGAGEMENT"):
        if "call back" in e.status.lower() and (cfg.as_of - e.date).days < cfg.window("callback_default"):
            rr.append(RuleResult("BR09", "DEFER", f"Customer asked for later contact ({e.signal_id})", [e.signal_id]))
            return _result("DEFERRED", rr, f"Customer asked to be called back ({e.signal_id})")
    done_after = [r for r in ctx.repair_orders
                  if r["work_state"] == "DONE" and r["subsystem"] == "General Service"
                  and r["close_date"] >= m.attrs["due_date"]]
    if done_after:
        rr.append(RuleResult("BR09", "SUPPRESS", "Service already completed after due date",
                             [r["repair_order_id"] for r in done_after]))
        return _result("NO_LEAD", rr, "Service already completed")
    confirm = [s.signal_id for s in c.of_kind("INSPECTION")]
    if m.attrs["hours_due"] or confirm:
        rr.append(RuleResult("BR09", "PASS", "Maintenance due by hours or confirmed by inspection", c.ids))
        return _result("LEAD", rr, "Preventive maintenance due", "OFF02", "Scheduled maintenance visit")
    rr.append(RuleResult("BR09", "INFO", "Due by date only (asset master); add as secondary offer", [m.signal_id]))
    return _result("NO_LEAD", rr, "Maintenance due by date only", offer_note="SECONDARY:OFF02")


def _decide_fault(c, ctx, cfg):
    rr = [RuleResult("BR04", "INFO", f"{len(c.signals)} record(s) on {c.subsystem} consolidated", c.ids)]
    ros, quotes = c.of_kind("REPAIR_ORDER"), c.of_kind("QUOTE")

    # BR05 - an open repair on this subsystem, anywhere on the machine.
    # An In Progress repair is a STATE, not a point event. It does not stop being open because it
    # was raised more than one consolidation window before the newest alert, so it must not be read
    # from the cluster alone: a 60-day-old open repair and today's Critical alert land in different
    # clusters, and the alert would have been sold as a fresh lead against work already under way.
    open_ids = sorted({s.signal_id for s in ros if s.status == "OPEN"}
                      | {r["repair_order_id"] for r in ctx.repair_orders
                         if r["work_state"] == "OPEN" and r["subsystem"] == c.subsystem
                         and not r["is_baseline"]})
    if open_ids:
        rr.append(RuleResult("BR05", "SUPPRESS", "In Progress repair already addresses this subsystem",
                             open_ids))
        return _result("ATTACH_TO_REPAIR", rr, f"Attach evidence to open repair {open_ids[0]}")

    # Quotes already won or being worked (BR06)
    if any(q.status == "ACCEPTED" for q in quotes):
        return _result("WON", rr + [RuleResult("BR06", "INFO", "Quote already accepted")], "Quote accepted")
    if any(q.status == "DRAFT" for q in quotes):
        rr.append(RuleResult("BR06", "SUPPRESS", "Dealer is preparing a quote (Draft)"))
        return _result("BEING_WORKED", rr, "Draft quote in progress")
    open_q = [q for q in quotes if q.status == "OPEN"]
    recent = [q for q in open_q if q.attrs["days_since_followup"] <= cfg.window("quote_followup")]
    if recent:
        rr.append(RuleResult("BR06", "SUPPRESS", "Open quote followed up within 14 days",
                             [q.signal_id for q in recent]))
        return _result("BEING_WORKED", rr, "Quote already being worked")
    stale_open = [q for q in open_q if q.attrs["is_valid"]]

    active, findings = _active(c), _findings(c)
    critical = any(s.severity >= CRITICAL for s in active)

    # Declined quotes (BR07)
    reengage = False
    declined = [q for q in quotes if q.status == "DECLINED"]
    if declined and not open_q:
        # A blank Last Follow-up Date made `last` NaT, and every comparison against NaT is
        # False: no evidence counted as new, the age test failed too, and the rule suppressed a
        # live lead while its own trace listed four newer records as evidence. Fall back to the
        # quote's own date, which the signal already carries.
        dated = [q.attrs["last_follow_up"] for q in declined if pd.notna(q.attrs["last_follow_up"])]
        last = max(dated) if dated else max(q.date for q in declined)
        new_ev = [s for s in active + findings if s.date > last]
        budget = any(q.attrs["loss_code"] == "BUDGET" for q in declined)
        if budget:
            if (cfg.as_of - last).days < cfg.window("declined_reengage"):
                rr.append(RuleResult("BR07", "DEFER",
                                     f"Budget decline less than {cfg.window('declined_reengage')} days ago",
                                     [q.signal_id for q in declined]))
                return _result("DEFERRED", rr, "Budget decline under 30 days ago")
            if not new_ev:
                rr.append(RuleResult("BR07", "SUPPRESS", "No new material evidence since decline"))
                return _result("NO_LEAD", rr, "Declined, no new evidence")
            rr.append(RuleResult("BR07", "PASS",
                                 f"{cfg.window('declined_reengage')} days or more since the budget decline, "
                                 "with new evidence",
                                 [q.signal_id for q in declined] + [s.signal_id for s in new_ev]))
            reengage = True
        else:
            if new_ev:
                rr.append(RuleResult("BR07", "REVIEW", "Declined for a non-budget reason; BR07 does not apply directly",
                                     [q.signal_id for q in declined]))
                rr.append(RuleResult("BR14", "REVIEW", "Re-engagement path uncertain"))
                return _result("REVIEW", rr, "Non-budget decline with new evidence")
            return _result("NO_LEAD", rr, "Declined, no new evidence")

    # BR08 strength
    corroborated = bool(findings or quotes or ros)
    strong = (critical or _repeated(c, cfg) or (active and corroborated) or bool(findings)
              or bool(stale_open) or reengage)
    if not strong:
        done = [s for s in ros if s.status == "DONE"]
        if done:
            return _result("NO_LEAD", rr + [RuleResult("BR08", "INFO", "Resolved by completed repair",
                                                        [s.signal_id for s in done])], "Resolved")
        rr.append(RuleResult("BR08", "FAIL", "Single Low/Info or Cleared events only"))
        return _result("NO_LEAD", rr, "Insufficient evidence")
    rr.append(RuleResult("BR08", "PASS",
                         "Critical active event" if critical else "Repeated or corroborated evidence",
                         [s.signal_id for s in active + findings + stale_open]))

    # BR13 warranty routing
    if ctx.warranty["warranty_active"]:
        if c.subsystem in cfg.wear_subsystems:
            if quotes:
                rr.append(RuleResult("BR13", "INFO", "Wear item already quoted as customer-pay"))
            else:
                rr.append(RuleResult("BR13", "REVIEW", "Under base warranty but subsystem is a wear item"))
                rr.append(RuleResult("BR14", "REVIEW", "Warranty vs customer-pay uncertain"))
                return _result("REVIEW", rr, "Warranty vs wear item")
        else:
            rr.append(RuleResult("BR13", "SUPPRESS",
                                 f"Base warranty active until {ctx.warranty['base_warranty_end']:%d %b %Y}"))
            return _result("WARRANTY_REVIEW", rr, "Route to warranty/service review", urgent=critical)
    else:
        rr.append(RuleResult("BR13", "PASS", "Base warranty not active"))

    rr.append(RuleResult("BR05", "PASS", "No open repair on this subsystem"))
    if reengage:
        return _result("LEAD", rr, "Re-engagement after budget decline", "OFF01",
                       "Diagnostic and revised repair discussion; do not resend the same quote", urgent=critical)
    if stale_open:
        rr.append(RuleResult("BR06", "PASS", "Valid open quote, last follow-up older than 14 days",
                             [q.signal_id for q in stale_open]))
        note = "Review the open quote" + (" together with the new alerts" if active else "")
        if len(stale_open) > 1:
            note = f"One review covering {len(stale_open)} open quotes" + (" and the new alerts" if active else "")
        return _result("LEAD", rr, "Open quote follow-up", "OFF05", note, urgent=critical)
    return _result("LEAD", rr, "Unresolved service need", "OFF01",
                   "Diagnostic appointment and repair discussion", urgent=critical)
