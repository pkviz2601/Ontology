"""Story content shared by the app and the exported report (no Streamlit here): how one lead moves through the roles,
and why a person matters more than any rule or agent. One source, so the two views cannot drift apart."""
from __future__ import annotations

from .diagrams import AMBER, BLUE, GREEN, GREY, RED, _BASE

# role flow: stage, who, what they do, what they must not do, hands off to
LEAD_FLOW = [
    ("1 · Clean data", "Data owner", "Reads the data-quality findings and fixes the source extracts; the engine is then re-run",
     "Leave a warning unfixed: a customer or dealer mismatch sends the machine to review", "The engine"),
    ("2 · Find and explain", "Engine (no person)", "Joins the evidence per machine, checks rules BR01-BR15, scores, routes to the dealer, writes the explanation",
     "Contact anyone. It only proposes", "Review task, lead, or 'not pursued'"),
    ("3 · Settle the doubt", "Service manager / dealer admin", "Takes REVIEW and WARRANTY_REVIEW machines: ownership, dealer, warranty vs customer-pay, consent",
     "Sell. A review task is not a sales lead", "Back to the engine: becomes a lead or is suppressed"),
    ("4 · Decide", "Service sales rep", "Opens the lead, reads issue, action, priority and proof, then approves, or rejects with a reason",
     "Contact before approving. Approve a lock-icon lead", "Contact step, or closed with a reason"),
    ("4b · Approve (only some leads)", "Account manager", "Approves leads for Account Manager Only customers (BR03)",
     "Let the sales rep approve these", "Sales rep"),
    ("5 · Contact and record", "Service sales rep", "Edits the AI draft, uses the permitted channel, records WON / LOST / DEFERRED with value",
     "Send the AI draft unread. Contact Do Not Contact customers", "Aftersales manager (through the log)"),
    ("6 · Learn", "Aftersales manager", "Reads rejection reasons and outcomes, tunes rules and weights, checks AI use and cost",
     "Change a rule without re-running the tests", "Next engine run"),
]


def lead_flow_dot() -> str:
    return "digraph G {" + _BASE % "LR" + f'''
  node [fontsize=10];
  d  [label="Data owner\\nfixes the source", fillcolor="{GREY}"];
  e  [label="Engine\\nfind · check ·\\nscore · explain", fillcolor="{BLUE}"];
  s  [label="Review task\\nService manager\\nsettles the doubt", fillcolor="{AMBER}", shape=hexagon];
  l  [label="Lead\\nSales rep decides", fillcolor="{AMBER}", shape=hexagon];
  a  [label="Account manager\\n(only if customer\\nasked for it)", fillcolor="{AMBER}", shape=hexagon];
  c  [label="Sales rep contacts\\nand records the\\noutcome", fillcolor="{GREEN}"];
  x  [label="Closed\\nreason kept", fillcolor="{RED}"];
  m  [label="Aftersales manager\\ntunes rules and weights", fillcolor="{GREY}"];
  n  [label="Not pursued\\nno person needed", fillcolor="{GREY}"];
  d -> e; e -> s [label="uncertain"]; e -> l [label="lead"]; e -> n [label="suppressed /\\nno lead"];
  s -> e [label="fixed, re-run", style=dashed];
  l -> a [label="AM Only"]; l -> c [label="approve"]; a -> c; l -> x [label="reject"];
  c -> m; x -> m; m -> e [label="next run", style=dashed];
}}'''


# why a person matters: layer, what it is good at, what it cannot do, what the person adds
WHY_HUMAN = [
    ("Rules (BR01-BR15, scoring)", "Same input, same answer. Consent, ownership, suppression, routing and score are exact and testable",
     "Judge what the data does not say: is the owner mismatch a typo or a sale? Rules can only mark the doubt (BR14)",
     "Resolves the doubt, so the machine can be decided"),
    ("Agents and AI (LangGraph, MCP tools, GPT-4o)", "Wording, plain-English explanation, answering questions, running the steps in order",
     "Be trusted. Output can sound right and be wrong, so every output is checked and the AI is kept read-only; it cannot approve, reject or contact",
     "Reads, edits and owns what is said to the customer"),
    ("The person", "Knows the customer, the timing and the relationship. Accountable for what is sent",
     "Be fast on thousands of records, or consistent every time",
     "Approves or rejects with a reason; the reason improves the rules"),
]

WHY_POINTS = [
    "**Rules protect the customer, the person protects the relationship.** A rule can stop a message to a Do Not Contact customer; only a person knows whether this is the right week to call.",
    "**The engine cannot be sure about everything.** Where ownership, consent, warranty or subsystem is uncertain it creates a review task instead of guessing.",
    "**Nothing reaches a customer without a name on it.** Approval, the reason, the role and the time are logged, so any contact can be explained.",
    "**Every decision teaches the next run.** Rejection reasons and WON / LOST / DEFERRED outcomes show where a rule or weight is wrong.",
    "**People are used sparingly.** Only leads and uncertain machines reach a person; suppressed and no-lead machines never do.",
]

ENFORCED = [
    "The approval gate is inside the data layer, so the dashboard, the tool server and the workflow all hit the same check.",
    "Identity comes from the signed-in user, never from an argument a screen or an AI could supply.",
    "Approvals and outcomes are append-only: changing your mind adds a row, nothing is overwritten.",
]
