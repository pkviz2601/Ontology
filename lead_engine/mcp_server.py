"""MCP tool server: the single, guarded interface used by the workflow, the UI and the voice agent.

Read tools are open. Write tools enforce rules inside the tool (not in a prompt).
Run:  python -m lead_engine.mcp_server        (stdio transport)
Works with mcp 2.x (MCPServer) and mcp 1.x (FastMCP).
"""
from __future__ import annotations

try:  # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from .config import load_config
from .engine import run
from .store import Store

server = _Server("aftersales-lead-engine")
_RUN = run(load_config())
_STORE = Store(_RUN.cfg.sqlite_path)
_STORE.save_decisions(_RUN.decisions, str(_RUN.cfg.as_of.date()))
_BY_ID = {d.opportunity_id: d for d in _RUN.decisions}


@server.tool()
def get_machine_context(asset_id: str) -> dict:
    """Everything about one machine: owner, dealer, consent, coverage and all evidence records."""
    ctx = _RUN.ontology.machine_context(asset_id)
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
def list_my_leads(dealer_id: str) -> list[dict]:
    """Ranked leads for one dealer only (callers never see other dealers' customers)."""
    return [{"opportunity_id": d.opportunity_id, "asset_id": d.asset_id, "customer": d.customer_name,
             "subsystem": d.subsystem, "offer": d.offer_id, "score": d.score, "band": d.band, "urgent": d.urgent}
            for d in _RUN.leads if d.dealer_id == dealer_id]


@server.tool()
def explain_lead(opportunity_id: str) -> str:
    """The BR15 explanation for a lead, citing every record and rule."""
    d = _BY_ID.get(opportunity_id)
    return d.explanation if d and d.outcome == "LEAD" else f"{opportunity_id} is not a lead"


@server.tool()
def check_rules(asset_id: str) -> list[dict]:
    """Outcome and rule results for every cluster on a machine."""
    r = _RUN.results[asset_id]
    return [{"subsystem": d.subsystem, "outcome": d.outcome, "reason": d.reason,
             "rules": [vars(x) for x in d.rule_results]} for d in r.decisions]


@server.tool()
def approve_outreach(opportunity_id: str, approver: str, approver_role: str, decision: str,
                     reason: str = "", confirmed: bool = False, channel: str = "dashboard") -> dict:
    """Human-only approval. Voice callers must pass confirmed=True after a read-back (VR01)."""
    if channel == "voice" and not confirmed:
        return {"error": "Read the action back to the user and call again with confirmed=True"}
    d = _BY_ID.get(opportunity_id)
    if d and "Account manager" in d.approvals_required and approver_role.lower() != "account manager" \
            and decision == "APPROVED":
        return {"error": "Account Manager Only customer: account-manager approval required (BR03)"}
    try:
        return _STORE.approve(opportunity_id, approver, approver_role, decision.upper(), reason, d.offer_id if d else "", channel)
    except ValueError as exc:
        return {"error": str(exc)}


@server.tool()
def record_outcome(opportunity_id: str, disposition: str, reason: str = "", value: float = 0.0,
                   recorded_by: str = "") -> dict:
    """Record WON / LOST / DEFERRED for an approved lead; links it to the originating signals."""
    try:
        return _STORE.record_outcome(opportunity_id, disposition.upper(), reason, value, recorded_by)
    except ValueError as exc:
        return {"error": str(exc)}


if __name__ == "__main__":
    server.run()
