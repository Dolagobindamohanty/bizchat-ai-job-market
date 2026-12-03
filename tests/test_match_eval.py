import json
from pathlib import Path
from bizchat.matcher import match_jobs


def _cases():
    return json.loads(Path("tests/fixtures/resume_jd_eval.json").read_text(encoding="utf-8"))


def test_resume_jd_eval_fixture_top_match():
    for case in _cases():
        result = match_jobs(case["profile"], case["jobs"], limit=10)
        assert result["items"], case["name"]
        assert str(result["items"][0]["job_id"]) == str(case["expected_top"]), case["name"]
        if len(result["items"]) > 1:
            assert result["items"][0]["score"] >= result["items"][1]["score"], case["name"]


def test_match_quality_gate():
    cases = _cases()
    correct = 0
    for case in cases:
        result = match_jobs(case["profile"], case["jobs"], limit=10)
        if result["items"] and str(result["items"][0]["job_id"]) == str(case["expected_top"]):
            correct += 1
    accuracy = correct / max(1, len(cases))
    assert accuracy >= 0.8, f"match quality gate failed: {accuracy:.2%} ({correct}/{len(cases)})"
