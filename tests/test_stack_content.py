"""The Architecture tab states facts about LangGraph, LangChain and MCP; keep them true."""
import re
from pathlib import Path

from ui import agents_content as ac
from ui import stack_content as sc

ROOT = Path(__file__).resolve().parent.parent


def test_langchain_is_really_not_used_in_project_code():
    for f in list((ROOT / "lead_engine").glob("*.py")) + list((ROOT / "ui").glob("*.py")) + [ROOT / "app.py", ROOT / "run_pipeline.py"]:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+langchain", text, re.M), f.name


def test_langgraph_structure_matches_the_workflow(engine_run):
    s = sc.langgraph_structure(engine_run)
    assert s["nodes"] == ["load_context", "correlate", "decide", "human_approval", "record"]
    assert ("decide", "human_approval", True) in s["edges"] and ("human_approval", "record", False) in s["edges"]
    assert "human_approval" in sc.langgraph_dot(s)


def test_mcp_tools_are_read_from_code_and_counts_agree():
    tools = sc.mcp_tools()
    assert len(tools) == ac.counts()["mcp_tools"] == 6
    writes = {t["Tool"] for t in tools if t["Type"] == "Write"}
    assert writes == {"approve_outreach", "record_outcome"}


def test_stack_rows_have_versions():
    rows = {r["Technology"]: r for r in sc.stack_rows()}
    assert rows["LangGraph"]["Version"][0].isdigit() and rows["MCP (Model Context Protocol)"]["Version"][0].isdigit()
    assert rows["LangChain"]["Version"].startswith("langchain-core")
