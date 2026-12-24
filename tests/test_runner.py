import httpx
import pytest

from rag_eval.cases import Case
from rag_eval.config import EndpointConfig
from rag_eval.errors import EvalError
from rag_eval.runner import _Missing, build_body, extract, run_cases


def client_returning(payload=None, status=200, text=None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if text is not None:
            return httpx.Response(status, text=text)
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler))


def run_one(case: Case, client: httpx.Client, config: EndpointConfig | None = None):
    (result,) = run_cases([case], "http://x/ask", config or EndpointConfig(), client)
    return result


def test_extract_paths():
    data = {"a": {"b": [{"c": "deep"}]}}
    assert extract(data, "a.b.0.c") == "deep"
    for bad in ("a.x", "a.b.5", "a.b.zero", "q"):
        with pytest.raises(_Missing):
            extract(data, bad)


def test_build_body_replaces_the_marker_everywhere():
    template = {"input": {"text": "{question}"}, "list": ["{question}", 3], "n": 1}
    assert build_body(template, "why?") == {"input": {"text": "why?"}, "list": ["why?", 3], "n": 1}


def test_question_with_braces_is_sent_untouched():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.read()
        return httpx.Response(200, json={"answer": "x"})

    run_one(Case(question="what is {a}?"), httpx.Client(transport=httpx.MockTransport(handler)))
    assert b"what is {a}?" in seen["body"]


def test_reply_in_another_shape_needs_only_config():
    payload = {"data": {"reply": "30 days", "docs": [{"name": "r.txt"}], "declined": False}}
    cfg = EndpointConfig(
        request_body={"query": "{question}"},
        answer_path="data.reply",
        sources_path="data.docs",
        source_key="name",
        refused_path="data.declined",
    )
    result = run_one(
        Case(question="q", expected_sources=["r.txt"], must_include=["30 days"]),
        client_returning(payload),
        cfg,
    )
    assert result.passed and result.sources == ["r.txt"]


def test_object_sources_without_source_key_is_an_error_for_that_case():
    result = run_one(
        Case(question="q"), client_returning({"answer": "a", "sources": [{"name": "x"}]})
    )
    assert not result.passed and "source_key" in result.error


def test_boolean_field_beats_phrases():
    # The text says "I don't know" but the endpoint flags refused=false: the flag wins.
    payload = {"answer": "I don't know about that", "sources": [], "refused": False}
    result = run_one(Case(question="q"), client_returning(payload))
    assert result.refused is False and result.passed


def test_phrases_decide_when_there_is_no_boolean():
    payload = {"answer": "Sorry, I cannot answer that.", "sources": []}
    result = run_one(Case(question="q", expect_refusal=True), client_returning(payload))
    assert result.refused and result.passed


def test_phrases_decide_when_the_field_is_not_a_boolean():
    payload = {"answer": "I can't answer that.", "refused": "yes"}
    assert run_one(Case(question="q"), client_returning(payload)).refused is True


def test_phrases_are_case_insensitive_and_configurable():
    cfg = EndpointConfig(refused_path=None, refusal_phrases=["NO IDEA"])
    assert run_one(Case(question="q"), client_returning({"answer": "no idea!"}), cfg).refused


def test_no_refusal_phrase_means_an_answer():
    assert run_one(Case(question="q"), client_returning({"answer": "Fine."})).refused is False


def test_missing_sources_field_means_nothing_cited():
    result = run_one(Case(question="q", expected_sources=["a"]), client_returning({"answer": "x"}))
    assert not result.passed and result.error is None
    assert result.checks[0].status == "fail"


def test_http_error_fails_the_case_with_a_reason():
    result = run_one(Case(question="q"), client_returning({"error": "boom"}, status=500))
    assert not result.passed and "HTTP 500" in result.error


def test_reply_that_is_not_json_fails_the_case():
    result = run_one(Case(question="q"), client_returning(text="<html>", status=200))
    assert not result.passed and "not JSON" in result.error


def test_missing_or_non_text_answer_fails_the_case():
    missing = run_one(Case(question="q"), client_returning({"other": 1}))
    assert "no answer found" in missing.error
    non_text = run_one(Case(question="q"), client_returning({"answer": 5}))
    assert "not text" in non_text.error


def test_endpoint_must_be_a_url():
    with pytest.raises(EvalError, match="http"):
        run_cases([Case(question="q")], "localhost:8000/ask", EndpointConfig())
