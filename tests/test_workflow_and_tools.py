"""Workflow interrupt, store guards and fast lane."""
from langgraph.types import Command

from lead_engine.engine import fast_lane
from lead_engine.store import Store
from lead_engine.workflow import build_graph


def test_workflow_pauses_for_approval(engine_run, tmp_path):
    store = Store(tmp_path / "t.db")
    graph = build_graph(engine_run.ontology, engine_run.cfg, store)
    thread = {"configurable": {"thread_id": "t1"}}
    out = graph.invoke({"asset_id": "AST001"}, thread)
    assert "__interrupt__" in out
    lead = out["__interrupt__"][0].value["leads"][0]
    final = graph.invoke(Command(resume=[{"opportunity_id": lead["opportunity_id"], "decision": "APPROVED"}]), thread)
    assert final["status"] == "APPROVALS_RECORDED"
    assert store.table("approvals")[0]["decision"] == "APPROVED"


def test_no_interrupt_without_lead(engine_run, tmp_path):
    graph = build_graph(engine_run.ontology, engine_run.cfg, Store(tmp_path / "t.db"))
    out = graph.invoke({"asset_id": "AST020"}, {"configurable": {"thread_id": "t2"}})
    assert "__interrupt__" not in out and out["status"] == "ATTACH_TO_REPAIR"


def test_outcome_requires_approval(engine_run, tmp_path):
    store = Store(tmp_path / "t.db")
    store.save_decisions(engine_run.decisions, "2026-11-03")
    try:
        store.record_outcome("OPP-AST003-Undercarriage", "WON")
        assert False, "should require approval"
    except ValueError:
        pass
    store.approve("OPP-AST003-Undercarriage", "Ravi", "Service Sales Lead", "APPROVED")
    res = store.record_outcome("OPP-AST003-Undercarriage", "WON", value=7800)
    assert set(res["linked_signals"]) == {"IN003", "Q003"}


def test_fast_lane_pins_urgent_lead():
    from lead_engine.config import load_config
    from lead_engine.engine import run
    fresh = run(load_config())                      # own run: does not change the shared fixture
    res = fast_lane(fresh, "AST013", "Hydraulics", "Hydraulic critical fault")
    assert any(d.urgent for d in res.leads)
    assert fresh.leads[0].urgent and len(fresh.leads) == 17
