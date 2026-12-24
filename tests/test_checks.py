from rag_eval.cases import Case
from rag_eval.checks import (
    check_forbidden_claims,
    check_refusal,
    check_required_content,
    check_sources,
    run_checks,
)


def test_sources_pass_fail_na():
    assert check_sources(["a.txt"], ["a.txt", "b.txt"]).status == "pass"
    fail = check_sources(["a.txt", "c.txt"], ["a.txt"])
    assert fail.status == "fail" and "c.txt" in fail.reason
    assert check_sources([], ["a.txt"]).status == "na"


def test_sources_fail_when_nothing_is_cited():
    assert check_sources(["a.txt"], []).status == "fail"


def test_sources_need_every_expected_name():
    assert check_sources(["a.txt", "b.txt"], ["b.txt"]).status == "fail"


def test_required_content_pass_fail_na():
    assert (
        check_required_content(["30 days"], "You have 30 Days.").status == "pass"
    )  # case-insensitive
    fail = check_required_content(["30 days", "receipt"], "You have 30 days.")
    assert fail.status == "fail" and "receipt" in fail.reason and "30 days" not in fail.reason
    assert check_required_content([], "anything").status == "na"


def test_forbidden_claims_pass_fail_na():
    assert check_forbidden_claims(["60 days"], "You have 30 days.").status == "pass"
    fail = check_forbidden_claims(["60 days"], "You have 60 DAYS.")  # case-insensitive
    assert fail.status == "fail" and "60 days" in fail.reason
    assert check_forbidden_claims([], "anything").status == "na"


def test_forbidden_claims_one_hit_among_several_fails():
    assert check_forbidden_claims(["a", "b"], "only b here").status == "fail"


def test_refusal_all_four_combinations():
    assert check_refusal(True, True).status == "pass"
    assert check_refusal(False, False).status == "pass"
    assert "answered" in check_refusal(True, False).reason
    assert "declined" in check_refusal(False, True).reason
    assert check_refusal(True, False).status == "fail"
    assert check_refusal(False, True).status == "fail"


def test_refusal_always_applies():
    # Never "na": a case with no other fields still checks that the endpoint answered.
    assert check_refusal(False, False).status != "na"


def test_run_checks_returns_the_four_in_order():
    case = Case(question="q", must_include=["x"])
    names = [r.name for r in run_checks(case, "x", [], False)]
    assert names == ["sources", "required_content", "forbidden_claims", "refusal"]
