"""The scenario runner behind the Test Cases page: every case must pass end to end."""
import pytest


def _failed_checks(result: dict) -> str:
    bad = [c for c in result.get("checks", []) if not c["passed"]]
    return f"status={result['status']} error={result.get('error')} failed={bad}"


def test_testcase_catalog_lists_data_and_chat_cases(api):
    ids = [t["id"] for t in api.get("/api/testcases").json()["testcases"]]
    assert ids == ["tc1", "tc2", "tc3", "tc4", "tc5", "tc6", "tc7"]


@pytest.mark.parametrize("tc_id,user_id", [
    ("tc1", "U0002"),   # clean data
    ("tc2", "U0037"),   # duplicate charge
    ("tc3", "U0001"),   # sync gap
    ("tc4", "U0117"),   # wrong category
    ("tc5", "U0002"),   # chat: valid question
    ("tc6", "U0002"),   # chat: spam blocked
    ("tc7", "U0006"),   # chat on a user with a sync gap
])
def test_scenario_runner_passes(api, tc_id, user_id):
    r = api.post(f"/api/testcases/{tc_id}/run", timeout=120)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["user_id"] == user_id
    assert result["status"] == "passed", _failed_checks(result)
    assert result["checks"] and result["processing"], "runner must return checks and processing steps"
    assert set(result) >= {"input", "processing", "output", "checks", "actions"}


def test_tc2_shows_pocket_claim_versus_our_verified_amount(api):
    out = api.post("/api/testcases/tc2/run", timeout=120).json()["output"]
    assert out["pocket_original"]["claimed_usd"] == 319.96
    assert out["verified"]["amount_usd"] == 159.98


def test_tc3_totals_return_to_baseline_plus_recovered_amount(api):
    out = api.post("/api/testcases/tc3/run", timeout=120).json()["output"]
    assert out["during_gap"]["completeness"]["status"] == "partial"
    assert round(out["after_reconcile_total_usd"] - out["before_gap_total_usd"], 2) == 83.25


def test_unknown_testcase_is_404(api):
    assert api.post("/api/testcases/tc99/run").status_code == 404
