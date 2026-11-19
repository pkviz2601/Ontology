"""Graphviz (DOT) diagrams for the About and Human-in-the-loop pages. Pure strings; rendered by st.graphviz_chart."""
from __future__ import annotations

_BASE = '''
  graph [rankdir=%s, bgcolor="transparent", pad=0.2, nodesep=0.35, ranksep=0.5, fontname="Helvetica"];
  node  [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#5b6b7a", fontcolor="#1b2530"];
  edge  [fontname="Helvetica", fontsize=9, color="#5b6b7a", fontcolor="#5b6b7a"];
'''

BLUE, GREEN, AMBER, RED, GREY = "#d6e6fa", "#d8f0dd", "#fde9bf", "#f8d4d0", "#e6e9ed"


def problem_to_solution() -> str:
    return "digraph G {" + _BASE % "LR" + f'''
  src [label="12 disconnected extracts\\nDealer · Customer · Consent · Asset\\nWarranty/Contract · Telematics · Repairs\\nInspections · Quotes · Engagement", fillcolor="{GREY}"];
  prob [label="No row is a lead.\\nEvidence is scattered, rules are\\nmanual, duplicates and risky\\noutreach are easy to miss", fillcolor="{RED}"];
  sol [label="Ontology-led lead engine\\nconnect by machine, apply 15 rules,\\nscore, explain, route", fillcolor="{BLUE}"];
  human [label="Dealer approves\\nbefore any contact", fillcolor="{GREEN}"];
  out [label="Ranked, explained, routed\\nlead list per dealer", fillcolor="{GREEN}"];
  src -> prob -> sol -> human -> out;
}}'''


def architecture() -> str:
    return "digraph G {" + _BASE % "TB" + f'''
  xl [label="Excel workbook\\n12 data sheets + Business Rules + Offers", fillcolor="{GREY}"];
  subgraph cluster_det {{
    label="Deterministic core (no LLM decides anything here)"; style="rounded,dashed"; color="#5b6b7a"; fontname="Helvetica"; fontsize=11;
    ing [label="1 ingest.py\\ntype, normalise, data-quality log", fillcolor="{BLUE}"];
    ont [label="2 ontology.py\\nmachine-centred graph (networkx)", fillcolor="{BLUE}"];
    sig [label="3 signals.py\\nevidence + 45-day correlation (BR04)", fillcolor="{BLUE}"];
    rul [label="4 rules.py\\nBR01-BR15: gates, suppressions, reviews", fillcolor="{BLUE}"];
    sco [label="5 scoring.py\\n0-100 score, band, offer, routing", fillcolor="{BLUE}"];
    exp [label="6 explain.py\\nBR15 explanation with record IDs", fillcolor="{BLUE}"];
  }}
  hum [label="Human approval gate\\nDealer service sales lead\\n(+ Account Manager if BR03)", fillcolor="{AMBER}", shape=hexagon];
  sto [label="store.py (SQLite)\\ndecisions, approvals, outcomes", fillcolor="{GREEN}"];
  llm [label="Azure OpenAI GPT-4o\\nrewrite text, draft message,\\njudge explanation, copilot Q&A\\n(guarded, read-only, never decides)", fillcolor="{GREY}", style="rounded,filled,dashed"];
  wf [label="workflow.py (LangGraph)\\nmcp_server.py (tools)\\nstreamlit app.py (UI)", fillcolor="{GREY}"];
  xl -> ing -> ont -> sig -> rul -> sco -> exp -> hum -> sto;
  exp -> llm [style=dashed, label="text only"];
  llm -> hum [style=dashed, label="draft for edit"];
  wf -> rul [style=dotted, label="wraps same functions", dir=none];
}}'''


def ontology() -> str:
    return "digraph G {" + _BASE % "LR" + f'''
  node [fontsize=10];
  Customer [fillcolor="{AMBER}"]; Dealer [fillcolor="{AMBER}"]; Consent [fillcolor="{RED}"];
  Machine [fillcolor="{BLUE}", penwidth=2, fontsize=13, label="Machine\\n(asset - the hub)"];
  Warranty [fillcolor="{GREEN}"]; ServiceContract [fillcolor="{GREEN}", label="ServiceContract"];
  TelematicsEvent [fillcolor="{GREY}", label="TelematicsEvent\\n(alerts, severity)"];
  MeterReading [fillcolor="{GREY}", label="MeterReading\\n(hours)"];
  RepairOrder [fillcolor="{GREY}", label="RepairOrder\\n(In Progress / Closed)"];
  Inspection [fillcolor="{GREY}"]; Quote [fillcolor="{GREY}", label="Quote\\n(Open / Declined / Draft...)"];
  Engagement [fillcolor="{GREY}", label="Engagement\\n(call-backs, declines)"];
  Customer -> Machine [label="OWNS"];
  Customer -> Dealer [label="SERVED_BY"];
  Customer -> Consent [label="HAS"];
  Machine -> Dealer [label="SERVICED_BY"];
  Machine -> Warranty [label="COVERED_BY"];
  Machine -> ServiceContract [label="COVERED_BY"];
  Machine -> TelematicsEvent [label="RAISED"];
  Machine -> MeterReading [label="REPORTED"];
  Machine -> RepairOrder [label="HAD_REPAIR"];
  Machine -> Inspection [label="HAD_INSPECTION"];
  Machine -> Quote [label="HAS_QUOTE"];
  Machine -> Engagement [label="ABOUT"];
}}'''


def decision_flow() -> str:
    return "digraph G {" + _BASE % "TB" + f'''
  s [label="One machine", fillcolor="{GREY}", shape=oval];
  g [label="Machine gates\\nBR01 owned + operating?\\nBR02 dealer agrees?\\nBR03 consent?", fillcolor="{BLUE}", shape=diamond];
  rv [label="REVIEW task\\n(BR14: a person resolves)", fillcolor="{AMBER}"];
  sp [label="SUPPRESSED\\n(storage / Do Not Contact)", fillcolor="{RED}"];
  c [label="Correlate evidence by subsystem\\n45-day window (BR04)", fillcolor="{BLUE}"];
  k [label="Cluster rules\\nBR05 open repair? BR06 live quote?\\nBR07 declined? BR08 strong signal?\\nBR13 warranty?", fillcolor="{BLUE}", shape=diamond];
  nl [label="NO LEAD / BEING WORKED /\\nATTACH TO REPAIR / DEFERRED / WON", fillcolor="{GREY}"];
  wr [label="WARRANTY REVIEW\\n(BR13)", fillcolor="{AMBER}"];
  l [label="LEAD\\nscore 0-100 + offer + dealer\\n+ BR15 explanation", fillcolor="{GREEN}"];
  h [label="Human approval\\n(Approve / Reject + reason)", fillcolor="{AMBER}", shape=hexagon];
  o [label="Contact customer,\\nrecord outcome (WON/LOST/DEFERRED)", fillcolor="{GREEN}"];
  s -> g;
  g -> rv [label="uncertain"]; g -> sp [label="blocked"]; g -> c [label="pass"];
  c -> k; k -> nl [label="suppress / wait"]; k -> wr [label="in warranty"]; k -> l [label="qualifies"];
  l -> h; h -> o [label="approved"];
  h -> nl [label="rejected\\n(reason logged)", style=dashed];
}}'''


def hitl() -> str:
    return "digraph G {" + _BASE % "LR" + f'''
  node [fontsize=10];
  subgraph cluster_m {{ label="Machine (deterministic)"; style="rounded,dashed"; color="#5b6b7a"; fontsize=11;
    e [label="Rules engine\\nBR01-BR15", fillcolor="{BLUE}"];
    ai [label="GPT-4o text help\\n(draft only)", fillcolor="{GREY}"]; }}
  subgraph cluster_h {{ label="Humans"; style="rounded,dashed"; color="#b07d00"; fontsize=11;
    r1 [label="1 Review task owner\\nresolve ownership, dealer,\\nwarranty, consent doubts", fillcolor="{AMBER}", shape=hexagon];
    r2 [label="2 Approval gate\\nService sales lead\\n(+ Account Manager)", fillcolor="{AMBER}", shape=hexagon];
    r3 [label="3 Edit AI draft,\\nmake the contact", fillcolor="{AMBER}", shape=hexagon];
    r4 [label="4 Record outcome\\nWON / LOST / DEFERRED", fillcolor="{AMBER}", shape=hexagon];
    r5 [label="5 Governance\\nreview rejections, tune weights", fillcolor="{AMBER}", shape=hexagon]; }}
  aud [label="Audit trail (SQLite)\\nwho, role, when, why, signal IDs", fillcolor="{GREEN}"];
  e -> r1 [label="REVIEW / WARRANTY_REVIEW"];
  e -> r2 [label="LEAD"];
  r2 -> ai [label="approved", style=dashed]; ai -> r3;
  r3 -> r4; r4 -> r5 [label="learning loop"]; r5 -> e [style=dashed, label="config.yaml"];
  r1 -> aud; r2 -> aud; r4 -> aud;
}}'''


def approval_sequence() -> str:
    """The LangGraph interrupt/resume cycle used by workflow.py."""
    return "digraph G {" + _BASE % "LR" + f'''
  a [label="load_context", fillcolor="{BLUE}"]; b [label="correlate", fillcolor="{BLUE}"]; c [label="decide\\n(rules, score)", fillcolor="{BLUE}"];
  d [label="human_approval\\ninterrupt() - graph PAUSES,\\nstate saved by checkpointer", fillcolor="{AMBER}", shape=hexagon];
  e [label="record\\nstore.approve()", fillcolor="{GREEN}"]; z [label="END", shape=oval, fillcolor="{GREY}"];
  a -> b -> c; c -> d [label="has a LEAD"]; c -> z [label="no lead"];
  d -> e [label="Command(resume=decisions)\\nsent by the approver"]; e -> z;
}}'''


def layered_architecture() -> str:
    return "digraph G {" + _BASE % "TB" + f'''
  compound=true; node [fontsize=10];
  subgraph cluster_ui {{ label="1 Presentation"; style="rounded,filled"; fillcolor="#f4f7fb"; color="#5b6b7a"; fontsize=11;
    app [label="app.py\nrouter + sidebar", fillcolor="{BLUE}"];
    pages [label="ui/ pages\nAbout Project · Lead Engine · Human in the Loop", fillcolor="{BLUE}"]; }}
  subgraph cluster_orch {{ label="2 Orchestration"; style="rounded,filled"; fillcolor="#fbf7ee"; color="#b07d00"; fontsize=11;
    wf [label="workflow.py\nLangGraph + approval interrupt", fillcolor="{AMBER}"];
    mcp [label="mcp_server.py\nguarded MCP tools", fillcolor="{AMBER}"];
    cli [label="run_pipeline.py\nbatch + fast lane", fillcolor="{AMBER}"]; }}
  subgraph cluster_core {{ label="3 Domain engine (deterministic)"; style="rounded,filled"; fillcolor="#f1f8f3"; color="#2f7d4a"; fontsize=11;
    ing [label="ingest.py", fillcolor="{GREEN}"]; ont [label="ontology.py", fillcolor="{GREEN}"];
    sig [label="signals.py", fillcolor="{GREEN}"]; rul [label="rules.py + custom_rules.py", fillcolor="{GREEN}"];
    sco [label="scoring.py", fillcolor="{GREEN}"]; exp [label="explain.py", fillcolor="{GREEN}"]; }}
  subgraph cluster_ai {{ label="4 AI services (guarded)"; style="rounded,filled"; fillcolor="#f5f5f7"; color="#5b6b7a"; fontsize=11;
    llm [label="llm.py\nAzure client", fillcolor="{GREY}"]; ai [label="ai.py\nrewrite · draft · judge", fillcolor="{GREY}"];
    cop [label="copilot.py\nread-only tools", fillcolor="{GREY}"]; }}
  subgraph cluster_data {{ label="5 Data and configuration"; style="rounded,filled"; fillcolor="#fbf1f0"; color="#b04a3f"; fontsize=11;
    xl [label="Excel workbook\n(read-only source)", fillcolor="{RED}"]; db [label="SQLite\ndecisions · approvals · outcomes", fillcolor="{RED}"];
    cfg [label="config.yaml\nrules_custom.yaml", fillcolor="{RED}"]; env [label=".env / secrets\n(keys, never shown)", fillcolor="{RED}"]; }}
  az [label="Azure OpenAI GPT-4o\n(external)", shape=component, fillcolor="{GREY}", style="filled,dashed"];
  app -> pages; pages -> rul [lhead=cluster_core, label="run()"]; pages -> ai [lhead=cluster_ai];
  pages -> db [label="approve / outcome"];
  wf -> rul [lhead=cluster_core]; mcp -> rul [lhead=cluster_core]; cli -> rul [lhead=cluster_core]; wf -> db;
  ing -> ont -> sig -> rul -> sco -> exp [style=invis];
  ai -> rul [style=invis]; cop -> ont [constraint=false, style=dashed, label="reads"];
  llm -> az [label="HTTPS"]; llm -> env [style=dashed, constraint=false];
  ing -> xl [constraint=false, style=dashed]; rul -> cfg [constraint=false, style=dashed];
}}'''


def request_flow() -> str:
    """What happens when a dealer opens the app and approves a lead."""
    return "digraph G {" + _BASE % "LR" + f'''
  u [label="Dealer user", shape=oval, fillcolor="{GREY}"];
  s [label="Streamlit page", fillcolor="{BLUE}"];
  c [label="Cached engine run\n(st.cache_resource)", fillcolor="{GREEN}"];
  e [label="Ontology + rules + score\n(Python, no LLM)", fillcolor="{GREEN}"];
  g [label="Approval gate\nstore.approve()", fillcolor="{AMBER}", shape=hexagon];
  d [label="SQLite audit trail", fillcolor="{RED}"];
  l [label="GPT-4o\n(optional text help)", fillcolor="{GREY}", style="filled,dashed"];
  u -> s [label="1 open / filter"]; s -> c [label="2 get_run(as_of)"]; c -> e [label="3 first run only"];
  e -> s [label="4 leads + explanations", style=dashed]; s -> l [label="5 rewrite / draft", style=dashed]; l -> s [style=dashed];
  u -> g [label="6 approve / reject"]; g -> d [label="7 logged"];
}}'''


def erd(tables: dict[str, dict]) -> str:
    """tables: name -> {"pk": str, "fks": [str], "others": int, "rows": int}. Edges are the ontology's relationships."""
    def node(name: str, t: dict) -> str:
        rows = f'<TR><TD BGCOLOR="{BLUE}" ALIGN="LEFT"><B>{name}</B> <FONT POINT-SIZE="9">({t["rows"]} rows)</FONT></TD></TR>'
        rows += f'<TR><TD ALIGN="LEFT">&#128273; {t["pk"]}</TD></TR>'
        rows += "".join(f'<TR><TD ALIGN="LEFT">&#8594; {fk}</TD></TR>' for fk in t["fks"])
        rows += f'<TR><TD ALIGN="LEFT"><FONT COLOR="#5b6b7a">+ {t["others"]} more columns</FONT></TD></TR>'
        return f'  {name} [shape=plaintext, label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="4">{rows}</TABLE>>];\n'
    edges = [("Dealer", "Customer", "1..N"), ("Dealer", "Asset", "1..N"), ("Customer", "Asset", "1..N"),
             ("Customer", "Consent", "1..1"), ("Asset", "Warranty", "1..1"), ("Asset", "Contract", "0..N"),
             ("Asset", "Telematics", "0..N"), ("Asset", "MeterReading", "0..N"), ("Asset", "RepairOrder", "1..N"),
             ("Asset", "Inspection", "1..N"), ("Asset", "Quote", "0..N"), ("Customer", "Engagement", "0..N"), ("Asset", "Engagement", "0..N")]
    body = "".join(node(n, t) for n, t in tables.items())
    body += "".join(f'  {a} -> {b} [label="{c}", arrowhead=crow, arrowtail=none];\n' for a, b, c in edges if a in tables and b in tables)
    return "digraph G {" + _BASE % "LR" + "  node [shape=plaintext];\n" + body + "}"


def agent_map() -> str:
    """Who talks to whom. Colours follow the agent kinds used on the Agents tab."""
    det, flow, skill, agent, tools, human = BLUE, AMBER, "#e9dcf7", GREEN, GREY, "#fff3cd"
    return "digraph G {" + _BASE % "LR" + f'''
  compound=true; node [fontsize=10];
  xl [label="Excel workbook", shape=cylinder, fillcolor="{GREY}"];
  subgraph cluster_p {{ label="Deterministic pipeline (no LLM)"; style="rounded,dashed"; color="#5b6b7a"; fontsize=11;
    a1 [label="A1 Data Steward", fillcolor="{det}"]; a2 [label="A2 Ontology Builder", fillcolor="{det}"];
    a3 [label="A3 Signal Correlator", fillcolor="{det}"]; a4 [label="A4 Rules Engine", fillcolor="{det}"];
    a5 [label="A5 Scoring Agent", fillcolor="{det}"]; a6 [label="A6 Explainer", fillcolor="{det}"]; }}
  hum [label="Human approval gate\\nservice sales lead\\n(+ account manager)", shape=hexagon, fillcolor="{human}"];
  a7 [label="A7 Approval Ledger\\n(SQLite audit trail)", fillcolor="{det}"];
  subgraph cluster_l {{ label="LLM-powered (Azure OpenAI GPT-4o)"; style="rounded,dashed"; color="#7a5fa6"; fontsize=11;
    a9 [label="A9 Explanation Rewriter", fillcolor="{skill}"]; a10 [label="A10 Customer Draft Writer", fillcolor="{skill}"];
    a11 [label="A11 Explanation Judge", fillcolor="{skill}"]; a12 [label="A12 Dealer Copilot\\n(tool-calling agent)", fillcolor="{agent}", penwidth=2]; }}
  a8 [label="A8 Lead Workflow\\n(LangGraph + interrupt)", fillcolor="{flow}"];
  a13 [label="A13 MCP Tool Server\\n(6 tools)", fillcolor="{tools}"]; a14 [label="A14 Voice Copilot\\n(scripted, no LLM)", fillcolor="{tools}"];
  xl -> a1 -> a2 -> a3 -> a4 -> a5 -> a6;
  a6 -> hum [label="lead + explanation"]; hum -> a7 [label="approve / reject + reason"];
  a6 -> a9 [style=dashed, label="on request"]; a6 -> a10 [style=dashed]; a6 -> a11 [style=dashed];
  a9 -> hum [style=dashed, label="text only"]; a10 -> hum [style=dashed, label="draft to edit"]; a11 -> hum [style=dashed, label="verdict"];
  a12 -> a2 [style=dashed, label="5 read-only tools", constraint=false];
  a8 -> a4 [label="same functions", style=dotted, constraint=false]; a8 -> hum [label="pauses here"];
  a14 -> a13 [label="calls"]; a13 -> a7 [label="write tools\\n(confirmed)", style=dashed]; a13 -> a4 [style=dotted, constraint=false];
}}'''
