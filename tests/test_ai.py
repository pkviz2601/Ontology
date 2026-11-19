"""GPT-4o layer tested with a fake Azure OpenAI client (no network, no keys)."""
import json
from types import SimpleNamespace as NS

from lead_engine.ai import draft_customer_message, judge_explanation, rewrite_explanation
from lead_engine.copilot import CopilotTools, ask
from lead_engine.llm import LLM


class FakeCompletions:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return NS(choices=[NS(message=self.replies.pop(0))])


def fake_llm(cfg, *replies):
    comp = FakeCompletions(replies)
    llm = LLM(cfg, client=NS(chat=NS(completions=comp)))
    return llm, comp


def text(content):
    return NS(content=content, tool_calls=None)


def tool_call(name, args, cid="c1"):
    return NS(content="", tool_calls=[NS(id=cid, function=NS(name=name, arguments=json.dumps(args)))])


def lead(engine_run, asset):
    return engine_run.results[asset].leads[0]


def test_fallback_without_keys(engine_run):
    llm = LLM(engine_run.cfg, client=None)
    llm._client = None
    d = lead(engine_run, "AST001")
    assert rewrite_explanation(d.explanation, llm)["ai"] is False
    assert "needs Azure OpenAI" in ask("hi", [], engine_run, llm)["answer"]
    assert draft_customer_message(d, engine_run.ontology.machine_context("AST001"), {}, llm)["text"]


def test_rewrite_rejected_when_ids_dropped(engine_run):
    d = lead(engine_run, "AST001")
    llm, _ = fake_llm(engine_run.cfg, text("A short summary without any record IDs."))
    res = rewrite_explanation(d.explanation, llm)
    assert res["ai"] is False and "rejected" in res["note"]


def test_rewrite_accepted_when_ids_kept(engine_run):
    d = lead(engine_run, "AST001")
    from lead_engine.llm import RECORD_ID
    ids = " ".join(sorted(set(RECORD_ID.findall(d.explanation))))
    llm, comp = fake_llm(engine_run.cfg, text(f"Friendly version citing {ids}."))
    res = rewrite_explanation(d.explanation, llm)
    assert res["ai"] is True
    assert comp.calls[0]["model"] == llm.deployment


def test_draft_blocks_prices_and_ids(engine_run):
    d = lead(engine_run, "AST003")
    ctx = engine_run.ontology.machine_context("AST003")
    llm, _ = fake_llm(engine_run.cfg, text("Your undercarriage repair is $7,800 (Q003)."))
    res = draft_customer_message(d, ctx, {}, llm)
    assert res["ai"] is False and "rejected" in res["note"]


def test_draft_account_manager_note(engine_run):
    d = lead(engine_run, "AST010")
    ctx = engine_run.ontology.machine_context("AST010")
    llm, _ = fake_llm(engine_run.cfg, text("Hello, we would like to review your tyre service."))
    res = draft_customer_message(d, ctx, {}, llm)
    assert res["channel"] == "account manager" and "account manager" in res["note"].lower()


def test_judge_combines_checks(engine_run):
    d = lead(engine_run, "AST001")
    llm, comp = fake_llm(engine_run.cfg, text(json.dumps({"verdict": "pass", "clarity": 4})))
    res = judge_explanation(d, llm)
    assert res["deterministic"]["cites_all_records"] and res["ai"]["verdict"] == "pass"
    assert comp.calls[0]["response_format"] == {"type": "json_object"}


def test_copilot_tool_loop(engine_run):
    llm, comp = fake_llm(engine_run.cfg, tool_call("list_leads", {"limit": 3}),
                         text("Call AST001 first: three High coolant alerts (TE0013, TE0012, TE0011)."))
    res = ask("Which lead first?", [], engine_run, llm, dealer_id="DLR01")
    assert res["tool_calls"][0]["tool"] == "list_leads" and "AST001" in res["answer"]
    tool_msg = [m for m in comp.calls[1]["messages"] if m["role"] == "tool"][0]
    assert "AST001" in tool_msg["content"] and "AST003" not in tool_msg["content"]  # dealer scope enforced


def test_copilot_scope_blocks_other_dealers(engine_run):
    tools = CopilotTools(engine_run, dealer_id="DLR01")
    assert "error" in tools.get_lead("AST003")       # AST003 belongs to DLR03
    assert "error" in tools.call("approve_outreach", {})  # no write tools exist
