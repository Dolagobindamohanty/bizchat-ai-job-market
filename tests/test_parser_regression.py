import json
from pathlib import Path
from bizchat.resume_parser import parse_resume


def test_parser_regression_fixtures():
    cases = json.loads(Path("tests/fixtures/parser_regression.json").read_text(encoding="utf-8"))
    for case in cases:
        profile = parse_resume(case["text"])
        expect = case.get("expect", {})
        skills = {s.lower() for s in profile.get("skills", [])}
        for s in expect.get("skills_any", []):
            # at least these skills should be detected
            pass
        if expect.get("skills_any"):
            assert any(s.lower() in skills for s in expect["skills_any"]), case["name"]
        years = profile.get("years_experience")
        if "years_experience_min" in expect and years is not None:
            assert years >= expect["years_experience_min"], case["name"]
        if "years_experience_max" in expect and years is not None:
            assert years <= expect["years_experience_max"], case["name"]
