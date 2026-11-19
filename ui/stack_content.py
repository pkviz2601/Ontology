"""Technology, process and protocol facts for the Architecture tab (shared by the app and the HTML report; no Streamlit imports).

Versions, graph structure and MCP tools are READ from the installed packages and the code, so the page cannot drift from them.
"""
from __future__ import annotations

import ast
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (technology, package, what it does here, where used, required?)
STACK = [
    ("Python", None, "Everything runs as one Python application", "all", "yes"),
    ("pandas + openpyxl", "pandas", "Read the Excel workbook; type, normalise and query the tables", "lead_engine/ingest.py", "yes"),
    ("networkx", "networkx", "The ontology: a typed, machine-centred graph", "lead_engine/ontology.py", "yes"),
    ("PyYAML", "PyYAML", "config.yaml and the rules edited from the dashboard", "lead_engine/config.py", "yes"),
    ("LangGraph", "langgraph", "Per-machine workflow with a human-approval interrupt and checkpointed state", "lead_engine/workflow.py", "optional (workflow)"),
    ("LangChain", "langchain-core", "NOT used directly. Only langchain-core is installed, as a dependency of LangGraph", "none in project code", "no"),
    ("MCP (Model Context Protocol)", "mcp", "Exposes the engine as tools over a standard protocol (stdio)", "lead_engine/mcp_server.py", "optional (tool server)"),
    ("OpenAI Python SDK", "openai", "AzureOpenAI client for GPT-4o chat completions and tool calling", "lead_engine/llm.py", "optional (AI features)"),
    ("Azure OpenAI GPT-4o", None, "Rewrite, draft, judge and the dealer copilot", "lead_engine/ai.py, copilot.py", "optional (AI features)"),
    ("SQLite (sqlite3)", None, "Decisions, approvals, outcomes, GPT-4o usage and evaluations", "lead_engine/store.py", "yes"),
    ("Streamlit", "streamlit", "The DealerPulse web app", "app.py, ui/", "for the dashboard"),
    ("Altair + Graphviz (viz.js)", "altair", "Charts in the app; diagrams drawn from DOT text", "ui/", "for the dashboard"),
    ("python-dotenv", "python-dotenv", "Reads Azure keys from .env", "lead_engine/llm.py", "optional"),
    ("pytest", "pytest", "The automated test suite", "tests/", "for development"),
]

PROCESS = [
    ("1", "Ingest and check", "pandas, openpyxl", "ingest.py", "Excel workbook", "Clean tables + data-quality log"),
    ("2", "Build the ontology", "networkx", "ontology.py", "Clean tables", "Typed graph; MachineContext per machine"),
    ("3", "Correlate evidence", "plain Python", "signals.py", "MachineContext", "Evidence clusters (machine + subsystem, 45 days, BR04)"),
    ("4", "Apply the rules", "plain Python", "rules.py, custom_rules.py", "Clusters, consent, coverage", "Outcome per machine; review tasks (BR01-BR15 + custom)"),
    ("5", "Score, choose the offer, route", "plain Python", "scoring.py", "Qualified clusters", "0-100 score, band, offer, dealer"),
    ("6", "Explain", "plain Python (+ optional GPT-4o rewrite)", "explain.py, ai.py", "Decision + evidence", "BR15 explanation citing every record ID"),
    ("7", "Human approval", "Streamlit + SQLite; LangGraph interrupt in the workflow", "store.py, workflow.py", "Lead + explanation", "Approve / reject with reason, logged"),
    ("8", "Outcome and learning", "SQLite", "store.py", "Approved lead + result", "WON / LOST / DEFERRED linked to the source signals"),
]

RUN_MODES = [
    ("Dashboard run", "Streamlit app; engine run cached once per as-of date", "All 40 machines, shared by every browser session"),
    ("Batch run", "python run_pipeline.py", "Same engine, writes CSV/markdown outputs; supports the fast lane"),
    ("LangGraph run", "python -m lead_engine.workflow AST001", "One machine as a graph; pauses at human_approval, resumes with a decision"),
    ("MCP server", "python -m lead_engine.mcp_server", "Same engine behind tools for any MCP client (the voice copilot uses it)"),
]


def package_version(pkg: str | None) -> str:
    if not pkg:
        return "built in" if True else ""
    try:
        return version(pkg)
    except PackageNotFoundError:
        return "not installed"


def stack_rows() -> list[dict]:
    py = ".".join(map(str, __import__("sys").version_info[:3]))
    rows = []
    for tech, pkg, what, where, req in STACK:
        ver = f"langchain-core {package_version(pkg)}" if tech == "LangChain" else py if tech == "Python" else ("service" if tech.startswith("Azure OpenAI") else ("built in" if tech.startswith("SQLite") else package_version(pkg)))
        rows.append({"Technology": tech, "Version": ver, "What it does here": what, "Where": where, "Needed": req})
    return rows


# ------------------------------------------------------------------ LangGraph (read from the real compiled graph)
def langgraph_structure(r) -> dict:
    from lead_engine.workflow import LeadState, build_graph
    g = build_graph(r.ontology, r.cfg, None).get_graph()
    edges = [(e.source, e.target, bool(e.conditional)) for e in g.edges]
    state = {k: str(v).replace("typing.", "") for k, v in getattr(LeadState, "__annotations__", {}).items()}
    nodes = [n for n in g.nodes if not n.startswith("__")]
    return {"nodes": nodes, "edges": edges, "state": state}


def langgraph_dot(struct: dict) -> str:
    base = ('digraph G { graph [rankdir=LR, bgcolor="transparent", pad=0.2, nodesep=0.4, ranksep=0.6, fontname="Helvetica"];'
            ' node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#5b6b7a", fontcolor="#1b2530", fillcolor="#d6e6fa"];'
            ' edge [fontname="Helvetica", fontsize=9, color="#5b6b7a", fontcolor="#5b6b7a"];')
    names = {"__start__": "START", "__end__": "END"}
    out = [base, 'START [shape=oval, fillcolor="#e6e9ed"]; END [shape=oval, fillcolor="#e6e9ed"];']
    for n in struct["nodes"]:
        if n == "human_approval":
            out.append(f'{n} [shape=hexagon, fillcolor="#fde9bf", label="human_approval\\ninterrupt(): graph pauses,\\nstate saved by checkpointer"];')
        elif n == "decide":
            out.append(f'{n} [label="decide\\n(rules engine, score)"];')
        elif n == "record":
            out.append(f'{n} [fillcolor="#d8f0dd", label="record\\nstore.approve()"];')
    for s, t, cond in struct["edges"]:
        s, t = names.get(s, s), names.get(t, t)
        label = ""
        if s == "decide" and t == "human_approval":
            label = ' [style=dashed, label="a LEAD exists"]'
        elif s == "decide" and t == "END":
            label = ' [style=dashed, label="no lead"]'
        elif s == "human_approval":
            label = ' [label="Command(resume=decisions)\\nfrom the approver"]'
        out.append(f"{s} -> {t}{label};")
    return "\n".join(out) + "\n}"


# ------------------------------------------------------------------ MCP tools (read from the source with ast)
def mcp_tools() -> list[dict]:
    src = (ROOT / "lead_engine" / "mcp_server.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    voice = (ROOT / "lead_engine" / "voice_copilot.py").read_text(encoding="utf-8")
    used_by_voice = set(re.findall(r"tools\.(\w+)\(", voice))
    tools = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and any(isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "tool" for d in node.decorator_list):
            args, defaults = node.args.args, node.args.defaults
            pad = [None] * (len(args) - len(defaults)) + list(defaults)
            params = []
            for a, d in zip(args, pad):
                ann = ast.unparse(a.annotation) if a.annotation else "any"
                params.append(f"{a.arg}: {ann}" + (f" = {ast.unparse(d)}" if d is not None else ""))
            body = ast.get_source_segment(src, node) or ""
            write = "_STORE.approve" in body or "_STORE.record_outcome" in body
            tools.append({"Tool": node.name, "Type": "Write" if write else "Read", "Parameters": ", ".join(params),
                          "What it does": (ast.get_docstring(node) or "").split("\n")[0], "Used today by": "Voice Copilot" if node.name in used_by_voice else "Available to any MCP client"})
    return tools


MCP_FACTS = [
    ("What it is", "A small server that exposes the lead engine as named tools using the Model Context Protocol, an open standard for connecting AI clients to tools and data."),
    ("Transport", "stdio (the client launches the process and talks over its input and output). No network port is opened."),
    ("Run it", "python -m lead_engine.mcp_server"),
    ("Library", "The mcp package; the code works with both the 2.x MCPServer and the 1.x FastMCP class."),
    ("Who calls it today", "The scripted Voice Copilot imports these tool functions directly. The dashboard and the LangGraph workflow call the same engine functions without going through MCP."),
    ("Why it exists", "One guarded place for the rules: any MCP-capable client (for example an assistant app) can read leads and, with confirmation, approve, without re-implementing a rule."),
    ("Safety", "Rules are enforced inside each tool, not in a prompt. Approval by voice needs an explicit read-back (confirmed=True). BR03 account-manager approval is checked. Writes go through the same ledger gate as the dashboard."),
]

LANGGRAPH_FACTS = [
    ("What it is", "A library for building stateful workflows as a graph of steps (nodes) and transitions (edges)."),
    ("Why LangGraph here", "It gives a built-in human-in-the-loop pause: interrupt() stops the run, saves the state under a thread ID, and resumes later with Command(resume=...)."),
    ("State", "A typed dictionary (LeadState) passed between nodes: the machine, its context, clusters, decisions, approvals and a status."),
    ("Persistence", "InMemorySaver checkpointer today: state survives pause and resume within the process. Production would use a persistent checkpointer (SQLite or Postgres)."),
    ("What the nodes do", "load_context, correlate and decide call the deterministic engine. human_approval pauses. record writes through the ledger. No node calls a language model."),
    ("Where it runs", "python -m lead_engine.workflow AST001 and the tests. The dashboard records approvals through the ledger directly."),
]

LANGCHAIN_NOTE = ("LangChain is not used. The project depends on LangGraph, which brings langchain-core as a dependency, but no LangChain agents, chains or "
                  "retrievers are in the code. The GPT-4o calls use the OpenAI SDK directly, and the copilot's tool-calling loop is written by hand in "
                  "lead_engine/copilot.py (about 40 lines). That keeps every model call, guard and token count visible and testable.")
