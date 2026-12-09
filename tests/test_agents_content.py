"""The Agents tab describes the code; these checks keep the two from drifting apart."""
from ui import agents_content as ac


def test_counts_match_the_roster_and_the_code():
    """`c["components"] == len(ac.AGENTS)` alone is a tautology - counts() returns that length."""
    c = ac.counts()
    assert len(ac.AGENTS) == 14
    assert c["components"] == 14
    assert c["llm_powered"] == 5 and c["llm_agents"] == 1 and c["llm_skills"] == 4
    assert c["mcp_tools"] == 6 and c["copilot_tools"] == 5 and c["workflow_nodes"] == 5


def test_every_agent_has_complete_facts_and_permissions():
    ids = [a["id"] for a in ac.AGENTS]
    assert len(ids) == len(set(ids))
    for a in ac.AGENTS:
        for key in ("name", "kind", "role", "autonomy", "model", "inputs", "outputs", "tools", "guardrails", "human", "code"):
            assert a[key], (a["id"], key)
        assert len(ac.PERMISSIONS[a["id"]]) == len(ac.PERMISSIONS_COLS)
        assert (ac.ROOT / a["code"].split(",")[0].strip()).exists(), a["code"]


def test_no_agent_may_contact_a_customer_or_approve_alone():
    contact, approve = ac.PERMISSIONS_COLS.index("Contacts a customer"), ac.PERMISSIONS_COLS.index("Approves a lead")
    for aid, perms in ac.PERMISSIONS.items():
        assert not perms[contact].startswith("Y"), aid
        assert not perms[approve].startswith("Y"), aid
    assert ac.counts()["autonomous_write_actions"] == 0


def test_story_data_and_actions_cover_every_agent():
    from ui import agents_story as st_
    ids = {a["id"] for a in ac.AGENTS}
    assert set(st_.DATA_PATH) == ids and set(st_.ACTIONS) == ids
    assert all(len(v) == 3 and all(v) for v in st_.DATA_PATH.values())
    assert {x.strip() for _, who, _, _ in st_.CHAPTERS for x in who.split("·")} == ids


def test_llm_agents_are_exactly_those_that_call_the_model():
    import re
    ai_src = (ac.ROOT / "lead_engine" / "ai.py").read_text(encoding="utf-8") + (ac.ROOT / "lead_engine" / "copilot.py").read_text(encoding="utf-8")
    features = set(re.findall(r'feature="(\w+)"', ai_src))
    assert features == {"rewrite", "draft", "judge", "critic", "copilot"}
    assert set(ac.FEATURE_AGENT) >= features
