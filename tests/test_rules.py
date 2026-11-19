"""Focused rule tests using the dataset's known cases."""


def rules_of(engine_run, asset_id):
    return {(r.rule_id, r.result) for d in engine_run.results[asset_id].decisions for r in d.rule_results}


def test_br01_sold_machine_goes_to_review(engine_run):
    assert ("BR01", "REVIEW") in rules_of(engine_run, "AST022")


def test_br03_do_not_contact(engine_run):
    for a in ("AST009", "AST019", "AST029", "AST039"):
        assert ("BR03", "SUPPRESS") in rules_of(engine_run, a)


def test_br03_account_manager_approval(engine_run):
    lead = engine_run.results["AST010"].leads[0]
    assert "Account manager" in lead.approvals_required


def test_br04_ast001_consolidated(engine_run):
    lead = engine_run.results["AST001"].leads[0]
    assert set(lead.signal_ids) == {"IN001", "RO001", "Q001", "EN001", "TE0013", "TE0012", "TE0011"}


def test_br04_two_quotes_one_lead(engine_run):
    leads = engine_run.results["AST038"].leads
    assert len(leads) == 1 and {"Q038A", "Q038B"} <= set(leads[0].signal_ids)


def test_br05_open_repair(engine_run):
    assert ("BR05", "SUPPRESS") in rules_of(engine_run, "AST020")


def test_br06_recent_followup(engine_run):
    assert ("BR06", "SUPPRESS") in rules_of(engine_run, "AST021")


def test_br07_reengage_and_defer(engine_run):
    assert ("BR07", "PASS") in rules_of(engine_run, "AST006")
    assert ("BR07", "DEFER") in rules_of(engine_run, "AST024")


def test_br08_weak_evidence(engine_run):
    assert ("BR08", "FAIL") in rules_of(engine_run, "AST028")


def test_br09_callback_requested(engine_run):
    assert ("BR09", "DEFER") in rules_of(engine_run, "AST032")


def test_br11_blocks_contract_with_open_condition(engine_run):
    assert ("BR11", "FAIL") in rules_of(engine_run, "AST026")


def test_br13_warranty_routing(engine_run):
    d = engine_run.results["AST005"].decisions[0]
    assert d.outcome == "WARRANTY_REVIEW" and d.urgent


def test_scores_match_design(engine_run):
    scores = {d.asset_id: d.score for d in engine_run.leads}
    assert scores["AST001"] == 83 and scores["AST013"] == 68 and scores["AST007"] == 66
    assert engine_run.leads[0].asset_id == "AST001" and engine_run.leads[0].band == "High"


def test_dq_findings_logged(engine_run):
    issues = [x["issue"] for x in engine_run.ds.dq_log]
    assert sum("before machine install" in i for i in issues) == 9
    assert sum("Last Service Date older" in i for i in issues) == 15
