"""The runner end to end: the real command line against a real HTTP server."""

import json
import shutil

import pytest
from fastapi import FastAPI

from demo.server import Settings, create_app
from rag_eval.__main__ import main

from .conftest import EXAMPLE_CONFIG, SAMPLE_DOCS, SAMPLE_TESTS, serve

LIMIT_NOTE = "Checks are fixed rules. Answers are not graded for quality."


def run_cli(tmp_path, tests, endpoint, *extra):
    out = tmp_path / "results.json"
    code = main(["run", str(tests), "--endpoint", endpoint, "--output", str(out), *extra])
    return code, (json.loads(out.read_text()) if out.exists() else None)


def write_tests(tmp_path, text):
    path = tmp_path / "tests.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def failed_checks(data):
    return {
        c["number"]: [k["name"] for k in c["checks"] if k["status"] == "fail"]
        for c in data["cases"]
        if not c["passed"]
    }


def test_sample_set_gives_the_totals_in_the_readme(tmp_path, demo_url, capsys):
    code, data = run_cli(tmp_path, SAMPLE_TESTS, f"{demo_url}/ask")
    assert (data["total"], data["passed"]) == (12, 8)
    assert data["pass_rate"] == 0.6667
    assert failed_checks(data) == {
        9: ["sources"],
        10: ["required_content"],
        11: ["forbidden_claims"],
        12: ["refusal"],
    }
    assert code == 1  # default minimum is 1.0
    out = capsys.readouterr().out
    assert "Passed 8 of 12 (66.7%)" in out
    assert out.rstrip().splitlines()[-1] == LIMIT_NOTE


def test_exit_code_follows_the_threshold(tmp_path, demo_url):
    endpoint = f"{demo_url}/ask"
    assert run_cli(tmp_path, SAMPLE_TESTS, endpoint, "--min-pass-rate", "0.66")[0] == 0
    assert run_cli(tmp_path, SAMPLE_TESTS, endpoint, "--min-pass-rate", "0.67")[0] == 1
    assert run_cli(tmp_path, SAMPLE_TESTS, endpoint, "--min-pass-rate", "0")[0] == 0


def test_a_rate_exactly_at_the_threshold_passes(tmp_path, demo_url):
    tests = write_tests(
        tmp_path,
        '- question: "Do you ship to Canada?"\n- {question: "Do you ship to Canada?", expect_refusal: true}\n',
    )
    code, data = run_cli(tmp_path, tests, f"{demo_url}/ask", "--min-pass-rate", "0.5")
    assert data["pass_rate"] == 0.5 and code == 0
    assert run_cli(tmp_path, tests, f"{demo_url}/ask", "--min-pass-rate", "0.51")[0] == 1


def test_all_passing_set_exits_zero_by_default(tmp_path, demo_url):
    tests = write_tests(
        tmp_path, '- {question: "Do you ship to Canada?", must_include: [canada]}\n'
    )
    assert run_cli(tmp_path, tests, f"{demo_url}/ask")[0] == 0


def test_refusal_case_passes_when_demo_declines_and_fails_when_it_answers(tmp_path, demo_url):
    declined = write_tests(
        tmp_path, '- {question: "What is the CEO\'s home address?", expect_refusal: true}\n'
    )
    assert run_cli(tmp_path, declined, f"{demo_url}/ask")[1]["passed"] == 1
    answered = write_tests(
        tmp_path, '- {question: "Do you ship to Canada?", expect_refusal: true}\n'
    )
    _, data = run_cli(tmp_path, answered, f"{demo_url}/ask")
    assert failed_checks(data) == {1: ["refusal"]}


def test_changing_a_document_makes_the_matching_case_fail_on_the_intended_check(tmp_path):
    docs = tmp_path / "docs"
    shutil.copytree(SAMPLE_DOCS, docs)
    path = docs / "returns-policy.txt"
    path.write_text(path.read_text().replace("30 days", "60 days"))
    with serve(create_app(Settings(docs_dir=docs))) as url:
        _, data = run_cli(tmp_path, SAMPLE_TESTS, f"{url}/ask")
    # Case 1 now fails because "30 days" is gone and the forbidden "60 days" is present.
    assert failed_checks(data)[1] == ["required_content", "forbidden_claims"]
    assert data["passed"] == 8  # case 1 stops passing, case 10 ("60 days" required) starts
    assert 10 not in failed_checks(data)


def test_a_different_response_shape_needs_only_a_config_file(tmp_path):
    other = FastAPI()

    @other.post("/chat")
    async def chat(body: dict) -> dict:
        found = "30 days" if "return" in body["query"] else "no idea"
        return {"data": {"reply": found, "docs": [{"name": "returns-policy.txt"}]}}

    config = tmp_path / "config.yaml"
    config.write_text(
        "request_body: {query: '{question}'}\n"
        "answer_path: data.reply\nsources_path: data.docs\nsource_key: name\nrefused_path: null\nrefusal_phrases: [no idea]\n"
    )
    tests = write_tests(
        tmp_path,
        '- {question: "May I return it?", expected_sources: [returns-policy.txt], must_include: ["30 days"]}\n'
        '- {question: "Unrelated?", expect_refusal: true}\n',
    )
    with serve(other) as url:
        code, data = run_cli(tmp_path, tests, f"{url}/chat", "--config", str(config))
    assert (code, data["passed"]) == (0, 2)  # the second case declines through the phrase "no idea"


def test_the_example_config_file_matches_the_endpoint_it_describes(tmp_path):
    example = FastAPI()

    @example.post("/chat")
    async def chat(body: dict) -> dict:
        if "return" in body["query"]:
            return {
                "data": {
                    "reply": "30 days",
                    "docs": [{"name": "returns-policy.txt"}],
                    "declined": False,
                }
            }
        return {"data": {"reply": "Sorry.", "docs": [], "declined": True}}

    tests = write_tests(
        tmp_path,
        '- {question: "May I return it?", expected_sources: [returns-policy.txt], must_include: ["30 days"]}\n'
        '- {question: "Unrelated?", expect_refusal: true}\n',
    )
    with serve(example) as url:
        code, data = run_cli(tmp_path, tests, f"{url}/chat", "--config", str(EXAMPLE_CONFIG))
    assert (code, data["passed"]) == (0, 2)


def test_unreachable_endpoint_exits_2_with_a_clear_message(tmp_path, closed_port_url, capsys):
    code, data = run_cli(tmp_path, SAMPLE_TESTS, closed_port_url)
    err = capsys.readouterr().err
    assert code == 2 and data is None
    assert "Cannot reach" in err and "Traceback" not in err


@pytest.mark.parametrize(
    "args",
    [
        ["run", "missing.yaml", "--endpoint", "http://127.0.0.1:1/ask"],
        ["run", str(SAMPLE_TESTS), "--endpoint", "not-a-url"],
        ["run", str(SAMPLE_TESTS), "--endpoint", "http://x", "--config", "missing.yaml"],
    ],
)
def test_setup_problems_exit_2_without_a_traceback(args, capsys):
    assert main(args) == 2
    err = capsys.readouterr().err
    assert err.startswith("error:") and "Traceback" not in err


@pytest.mark.parametrize("rate", ["1.5", "-0.1", "abc"])
def test_bad_threshold_is_a_usage_error(rate):
    with pytest.raises(SystemExit) as exc:
        main(["run", str(SAMPLE_TESTS), "--endpoint", "http://x", "--min-pass-rate", rate])
    assert exc.value.code == 2


def test_unwritable_output_exits_2(tmp_path, demo_url, capsys):
    code = main(
        [
            "run",
            str(SAMPLE_TESTS),
            "--endpoint",
            f"{demo_url}/ask",
            "--output",
            str(tmp_path / "no" / "r.json"),
        ]
    )
    assert code == 2 and "cannot write" in capsys.readouterr().err


def test_report_lists_a_reason_for_every_failure(tmp_path, demo_url, capsys):
    run_cli(tmp_path, SAMPLE_TESTS, f"{demo_url}/ask")
    out = capsys.readouterr().out
    for fragment in (
        "missing source shipping-policy.txt",
        'answer lacks "60 days"',
        'contains "Canada"',
        "expected a refusal",
    ):
        assert fragment in out
