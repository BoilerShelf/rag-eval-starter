"""The four checks. Plain rules, no model, so a run gives the same result every time."""

from dataclasses import dataclass
from typing import Literal

from rag_eval.cases import Case

Status = Literal["pass", "fail", "na"]

SOURCES = "sources"
REQUIRED_CONTENT = "required_content"
FORBIDDEN_CLAIMS = "forbidden_claims"
REFUSAL = "refusal"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    reason: str = ""


def _contains(answer: str, phrase: str) -> bool:
    return phrase.casefold() in answer.casefold()


def check_sources(expected: list[str], cited: list[str]) -> CheckResult:
    if not expected:
        return CheckResult(SOURCES, "na")
    missing = [name for name in expected if name not in cited]
    if missing:
        shown = ", ".join(cited) if cited else "none"
        return CheckResult(SOURCES, "fail", f"missing source {', '.join(missing)} (cited: {shown})")
    return CheckResult(SOURCES, "pass")


def check_required_content(must_include: list[str], answer: str) -> CheckResult:
    if not must_include:
        return CheckResult(REQUIRED_CONTENT, "na")
    missing = [phrase for phrase in must_include if not _contains(answer, phrase)]
    if missing:
        quoted = ", ".join(f'"{p}"' for p in missing)
        return CheckResult(REQUIRED_CONTENT, "fail", f"answer lacks {quoted}")
    return CheckResult(REQUIRED_CONTENT, "pass")


def check_forbidden_claims(must_not_include: list[str], answer: str) -> CheckResult:
    if not must_not_include:
        return CheckResult(FORBIDDEN_CLAIMS, "na")
    found = [phrase for phrase in must_not_include if _contains(answer, phrase)]
    if found:
        quoted = ", ".join(f'"{p}"' for p in found)
        return CheckResult(FORBIDDEN_CLAIMS, "fail", f"answer contains {quoted}")
    return CheckResult(FORBIDDEN_CLAIMS, "pass")


def check_refusal(expect_refusal: bool, refused: bool) -> CheckResult:
    if expect_refusal == refused:
        return CheckResult(REFUSAL, "pass")
    if expect_refusal:
        return CheckResult(REFUSAL, "fail", "expected a refusal but the endpoint answered")
    return CheckResult(REFUSAL, "fail", "expected an answer but the endpoint declined")


def run_checks(case: Case, answer: str, cited: list[str], refused: bool) -> list[CheckResult]:
    return [
        check_sources(case.expected_sources, cited),
        check_required_content(case.must_include, answer),
        check_forbidden_claims(case.must_not_include, answer),
        check_refusal(case.expect_refusal, refused),
    ]
