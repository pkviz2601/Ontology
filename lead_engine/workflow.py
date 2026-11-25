"""LangGraph agent workflow for ONE machine, with a human-approval interrupt.

Nodes: load_context -> correlate -> decide -> human_approval -> record
The decide node calls the deterministic rules engine and writes the explanation with it; there
is no separate explain node. No node calls a language model unless `llm.polish_on_run` is on in
config.yaml, in which case decide reaches the optional rewrite. human_approval pauses the graph
until a person resumes it.
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .config import Config
from .engine import evaluate_machine
from .ontology import Ontology
from .principal import Principal
from .signals import build_signals, correlate
from .store import Store


class LeadState(TypedDict, total=False):
    asset_id: str
    context_summary: dict[str, Any]
    clusters: list[dict[str, Any]]
    decisions: list[dict[str, Any]]
    approvals: list[dict[str, Any]]
    status: str
    errors: list[str]


def build_graph(ont: Ontology, cfg: Config, store: Store | None = None,
                principal: Principal | None = None, checkpointer=None):
    """Compile the one-machine workflow.

    `principal` is who the graph is acting for. It is fixed when the graph is built, never read
    from the resume payload: the payload travels through a checkpointer and is chosen by whoever
    resumes the thread, so letting it name the approver and their role would make BR03 a matter
    of what the caller typed. The payload decides only WHAT (which opportunity, approve or
    reject, why); the principal decides WHO.

    `checkpointer` defaults to an in-memory saver, which loses every paused thread when the
    process exits. Pass a durable one (for example langgraph's SqliteSaver) in a deployment
    where an interrupted approval has to survive a restart.
    """
    who = principal or Principal.demo(channel="workflow")

    def load_context(state: LeadState) -> LeadState:
        ctx = ont.machine_context(state["asset_id"])
        return {"context_summary": {"model": ctx.asset["model"], "customer": ctx.customer["customer_name"],
                                    "dealer": ctx.dealer["dealer_name"], "consent": ctx.consent["restriction"]}}

    def correlate_node(state: LeadState) -> LeadState:
        ctx = ont.machine_context(state["asset_id"])
        cl = correlate(build_signals(ctx, cfg), cfg)
        return {"clusters": [{"subsystem": c.subsystem, "signals": c.ids} for c in cl]}

    def decide(state: LeadState) -> LeadState:
        res = evaluate_machine(state["asset_id"], ont, cfg)
        if store:
            store.save_decisions(res.decisions, str(cfg.as_of.date()))
        return {"decisions": [d.to_dict() for d in res.decisions], "status": res.outcome}

    def route(state: LeadState) -> str:
        return "human_approval" if any(d["outcome"] == "LEAD" for d in state["decisions"]) else END

    def human_approval(state: LeadState) -> LeadState:
        leads = [d for d in state["decisions"] if d["outcome"] == "LEAD"]
        answers = interrupt({"message": "Approve or reject each lead before any customer contact",
                             "leads": [{"opportunity_id": d["opportunity_id"], "score": d["score"],
                                        "offer": d["offer_id"], "explanation": d["explanation"]} for d in leads]})
        return {"approvals": answers}

    def record(state: LeadState) -> LeadState:
        errors: list[str] = []
        # Which opportunities this run actually produced, and whose they are. The resume payload
        # names an opportunity, and naming one is itself an authorisation decision: without this
        # a principal scoped to one dealer could resume a thread and approve another dealer's
        # lead. The decisions come from the decide node, not from the payload.
        scope = {d["opportunity_id"]: d.get("dealer_id", "") for d in state.get("decisions", [])}
        for a in state.get("approvals", []):
            if not store:
                continue
            opp = a.get("opportunity_id", "?")
            if opp not in scope:
                errors.append(f"{opp}: not an opportunity from this run")
                continue
            if not who.may_access_dealer(scope[opp]):
                errors.append(f"{opp}: belongs to {scope[opp]}, outside {who.describe()}")
                continue
            try:
                store.approve(opp, who.user_id, who.role, a["decision"],
                              a.get("reason", ""), a.get("offer_id", ""), who.channel,
                              authenticated=who.authenticated)
            except (ValueError, KeyError) as exc:
                # A refused approval must stop the graph quietly, not take the process down.
                errors.append(f"{a.get('opportunity_id', '?')}: {exc}")
        return {"status": "APPROVALS_REFUSED" if errors else "APPROVALS_RECORDED",
                "errors": errors}

    g = StateGraph(LeadState)
    g.add_node("load_context", load_context)
    g.add_node("correlate", correlate_node)
    g.add_node("decide", decide)
    g.add_node("human_approval", human_approval)
    g.add_node("record", record)
    g.add_edge(START, "load_context")
    g.add_edge("load_context", "correlate")
    g.add_edge("correlate", "decide")
    g.add_conditional_edges("decide", route, ["human_approval", END])
    g.add_edge("human_approval", "record")
    g.add_edge("record", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def demo(asset_id: str = "AST001") -> None:
    """Run one machine, show the interrupt, then resume with an approval."""
    from .config import load_config
    from .ingest import load_dataset
    cfg = load_config()
    ont = Ontology(load_dataset(cfg))
    store = Store(cfg.sqlite_path)
    graph = build_graph(ont, cfg, store, Principal.demo("Ravi", "Service Sales Lead", channel="workflow"))
    thread = {"configurable": {"thread_id": f"lead-{asset_id}"}}
    out = graph.invoke({"asset_id": asset_id}, thread)
    pending = out.get("__interrupt__")
    if not pending:
        print(f"{asset_id}: {out['status']} - no approval needed")
        return
    payload = pending[0].value
    print(f"{asset_id}: paused for human approval")
    for lead in payload["leads"]:
        print(f"\n{lead['explanation']}\n")
    # Only the decision travels in the payload; who is approving came from the principal above.
    answers = [{"opportunity_id": l["opportunity_id"], "decision": "APPROVED"} for l in payload["leads"]]
    final = graph.invoke(Command(resume=answers), thread)
    print("Resumed:", final["status"])


if __name__ == "__main__":
    import sys
    demo(sys.argv[1] if len(sys.argv) > 1 else "AST001")
