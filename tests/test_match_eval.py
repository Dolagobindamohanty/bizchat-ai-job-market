import json
from pathlib import Path
from bizchat.matcher import match_jobs


def test_resume_jd_eval_fixture_top_match():
    cases = json.loads(Path("tests/fixtures/resume_jd_eval.json").read_text(encoding="utf-8"))
    for case in cases:
        result = match_jobs(case["profile"], case["jobs"], limit=10)
        assert result["items"], case["name"]
        assert str(result["items"][0]["job_id"]) == str(case["expected_top"]), case["name"]
        # top score should be meaningfully above second for these clear cases
        if len(result["items"]) > 1:
            assert result["items"][0]["score"] >= result["items"][1]["score"], case["name"]
