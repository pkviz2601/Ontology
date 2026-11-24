"""MCP tool server: the single, guarded interface used by the workflow, the UI and the voice agent.

Read tools are scoped. Write tools enforce rules inside the tool AND inside the store (not in a prompt).

Identity is NOT a tool argument. It is established once, when the server process starts, from the
environment that launched it (see `lead_engine.principal`). That is the whole point: a caller - and
in particular an LLM driving these tools - can choose any argument it likes, so no argument can be
allowed to decide who the caller is, which dealer they work for, or whether they confirmed anything.

Launch for a real person:
    LEAD_ENGINE_USER=r.sharma LEAD_ENGINE_ROLE="Account Manager" LEAD_ENGINE_DEALER=DLR01 \
        python -m lead_engine.mcp_server
Works with mcp 2.x (MCPServer) and mcp 1.x (FastMCP).
"""
from __future__ import annotations

try:  # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from .config import load_config
from .engine import run
from .principal import Principal
from .store import Store

server = _Server("aftersales-lead-engine")
_RUN = run(load_config())
_STORE = Store(_RUN.cfg.sqlite_path, as_of=str(_RUN.cfg.as_of.date()),
               require_authenticated=bool(_RUN.cfg.raw.get("storage", {}).get("require_authenticated", False)))
_STORE.save_decisions(_RUN.decisions, str(_RUN.cfg.as_of.date()), full_run=True)
_BY_ID = {d.opportunity_id: d for d in _RUN.decisions}

# Established once, from the launching environment. Never taken from a tool argument.
PRINCIPAL = Principal.from_env(channel="mcp")


def _dealer_of_asset(asset_id: str) -> str | None:
    res = _RUN.results.get(asset_id)
    return res.decisions[0].dealer_id if res and res.decisions else None


def _denied(what: str) -> dict:
    return {"error": f"{what} is not in your dealer scope or does not exist"}


@server.tool()
def get_machine_context(asset_id: str) -> dict:
    """Everything about one machine: owner, dealer, consent, coverage and all evidence records."""
    if not PRINCIPAL.may_access_dealer(_dealer_of_asset(asset_id)):
        return _denied(asset_id)
    try:
        ctx = _RUN.ontology.machine_context(asset_id)
    except (KeyError, IndexError):
        return _denied(asset_id)
    keep = lambda rows, keys: [{k: str(r[k]) for k in keys} for r in rows]  # noqa: E731
    return {
        "asset": {k: str(v) for k, v in ctx.asset.items()},
        "customer": ctx.customer["customer_name"], "dealer": ctx.dealer["dealer_name"],
        "consent": ctx.consent["restriction"], "warranty_active": bool(ctx.warranty["warranty_active"]),
        "telematics": keep(ctx.telematics, ["event_id", "event_date", "event_code", "severity", "event_status"]),
        "repair_orders": keep(ctx.repair_orders, ["repair_order_id", "open_date", "status", "subsystem"]),
        "inspections": keep(ctx.inspections, ["inspection_id", "inspection_date", "observation"]),
        "quotes": keep(ctx.quotes, ["quote_id", "status", "amount", "last_follow_up_date"]),
    }


@server.tool()
def list_my_leads() -> list[dict]:
    """Ranked leads for this caller's dealer scope (callers never see other dealers' customers)."""
    return [{"opportunity_id": d.opportunity_id, "asset_id": d.asset_id, "customer": d.customer_name,
             "subsystem": d.subsystem, "offer": d.offer_id, "score": d.score, "band": d.band, "urgent": d.urgent}
            for d in _RUN.leads if PRINCIPAL.may_access_dealer(d.dealer_id)]


@server.tool()
def explain_lead(opportunity_id: str) -> str:
    """The BR15 explanation for a lead, citing every record and rule."""
    d = _BY_ID.get(opportunity_id)
    if d is None or not PRINCIPAL.may_access_dealer(d.dealer_id):
        return f"{opportunity_id} is not in your dealer scope or does not exist"
    return d.explanation if d.outcome == "LEAD" else f"{opportunity_id} is not a lead"


@server.tool()
def check_rules(asset_id: str) -> list[dict] | dict:
    """Outcome and rule results for every cluster on a machine."""
    r = _RUN.results.get(asset_id)
    if r is None or not PRINCIPAL.may_access_dealer(_dealer_of_asset(asset_id)):
        return _denied(asset_id)
    return [{"subsystem": d.subsystem, "outcome": d.outcome, "reason": d.reason,
             "rules": [vars(x) for x in d.rule_results]} for d in r.decisions]


@server.tool()
def approve_outreach(opportunity_id: str, decision: str, reason: str = "", confirmed: bool = False) -> dict:
    """Approve or reject outreach for one lead, as the identity this server runs as.

    There is deliberately no `approver`, `approver_role` or `channel` argument: those come from the
    server's principal, so a caller cannot assert who it is or claim a channel that skips a check.
    `confirmed` must be True for any non-dashboard channel (VR01 read-back).

    BR03 is enforced here for a clear error, and again inside Store.approve, which is authoritative.
    """
    decision = str(decision or "").strip().upper()
    if PRINCIPAL.channel != "dashboard" and not confirmed:
        return {"error": "Read the action back to the user and call again with confirmed=True"}
    d = _BY_ID.get(opportunity_id)
    if d is None or not PRINCIPAL.may_access_dealer(d.dealer_id):
        return _denied(opportunity_id)
    if "Account manager" in d.approvals_required and decision == "APPROVED" and not PRINCIPAL.is_account_manager:
        return {"error": "Account Manager Only customer: account-manager approval required (BR03)"}
    try:
        return _STORE.approve(opportunity_id, PRINCIPAL.user_id, PRINCIPAL.role, decision, reason,
                              d.offer_id, PRINCIPAL.channel, authenticated=PRINCIPAL.authenticated)
    except ValueError as exc:
        return {"error": str(exc)}


@server.tool()
def record_outcome(opportunity_id: str, disposition: str, reason: str = "", value: float = 0.0) -> dict:
    """Record WON / LOST / DEFERRED for an approved lead; links it to the originating signals."""
    d = _BY_ID.get(opportunity_id)
    if d is None or not PRINCIPAL.may_access_dealer(d.dealer_id):
        return _denied(opportunity_id)
    try:
        return _STORE.record_outcome(opportunity_id, str(disposition or "").strip().upper(), reason, value,
                                     PRINCIPAL.user_id, authenticated=PRINCIPAL.authenticated)
    except ValueError as exc:
        return {"error": str(exc)}


if __name__ == "__main__":
    server.run()
