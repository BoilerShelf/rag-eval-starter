"""The terminal table and the JSON results file."""

import json
from pathlib import Path

from rag_eval.runner import CaseResult

LIMIT_NOTE = "Checks are fixed rules. Answers are not graded for quality."
_QUESTION_WIDTH = 52


def pass_rate(results: list[CaseResult]) -> float:
    return sum(r.passed for r in results) / len(results) if results else 0.0


def meets_minimum(rate: float, minimum: float) -> bool:
    # The small allowance keeps 9 of 12 meeting a minimum of 0.75 despite float rounding.
    return rate + 1e-9 >= minimum


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _QUESTION_WIDTH else text[: _QUESTION_WIDTH - 3] + "..."


def failure_reasons(result: CaseResult) -> list[str]:
    if result.error:
        return [result.error]
    return [f"{c.name}: {c.reason}" for c in result.checks if c.status == "fail"]


def render(results: list[CaseResult], endpoint: str, minimum: float) -> str:
    rows = []
    for number, result in enumerate(results, start=1):
        failed = [c.name for c in result.checks if c.status == "fail"]
        if result.error:
            failed = ["response"]
        rows.append(
            (
                str(number),
                "PASS" if result.passed else "FAIL",
                ", ".join(failed) or "-",
                _short(result.case.question),
            )
        )
    headers = ("#", "Result", "Failed checks", "Question")
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    line = "  ".join("-" * w for w in widths)

    def fmt(cells: tuple[str, ...]) -> str:
        return "  ".join(c.ljust(w) for c, w in zip(cells, widths, strict=True)).rstrip()

    out = [f"Endpoint: {endpoint}", "", fmt(headers), line, *(fmt(r) for r in rows), ""]
    failing = [(n, r) for n, r in enumerate(results, start=1) if not r.passed]
    if failing:
        out.append("Why cases failed:")
        for number, result in failing:
            for reason in failure_reasons(result):
                out.append(f"  {number}. {reason}")
        out.append("")
    passed = sum(r.passed for r in results)
    rate = pass_rate(results)
    verdict = "OK" if meets_minimum(rate, minimum) else "BELOW MINIMUM"
    out.append(
        f"Passed {passed} of {len(results)} ({rate:.1%}). Minimum pass rate {minimum:.1%}: {verdict}."
    )
    out.append(LIMIT_NOTE)
    return "\n".join(out)


def write_json(path: Path, results: list[CaseResult], endpoint: str, minimum: float) -> None:
    rate = pass_rate(results)
    payload = {
        "endpoint": endpoint,
        "total": len(results),
        "passed": sum(r.passed for r in results),
        "pass_rate": round(rate, 4),
        "min_pass_rate": minimum,
        "meets_minimum": meets_minimum(rate, minimum),
        "cases": [
            {
                "number": number,
                "question": r.case.question,
                "passed": r.passed,
                "error": r.error,
                "answer": r.answer,
                "sources": r.sources,
                "refused": r.refused,
                "checks": [
                    {"name": c.name, "status": c.status, "reason": c.reason} for c in r.checks
                ],
            }
            for number, r in enumerate(results, start=1)
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
