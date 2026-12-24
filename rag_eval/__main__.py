"""Command line: python -m rag_eval run tests.yaml --endpoint URL"""

import argparse
import sys
from pathlib import Path

from rag_eval.cases import load_cases
from rag_eval.config import load_config
from rag_eval.errors import EvalError
from rag_eval.report import meets_minimum, pass_rate, render, write_json
from rag_eval.runner import run_cases


def _rate(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number") from None
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag_eval", description="Test a RAG endpoint.")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run a test file against an endpoint")
    run.add_argument("tests", type=Path, help="the YAML test file")
    run.add_argument("--endpoint", required=True, help="URL that receives each question")
    run.add_argument(
        "--min-pass-rate", type=_rate, default=1.0, help="exit 1 below this rate (default 1.0)"
    )
    run.add_argument("--output", type=Path, default=Path("results.json"), help="JSON results file")
    run.add_argument(
        "--config", type=Path, default=None, help="request body, response paths, refusal phrases"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    # argparse exits with code 2 on a usage error, the same code as the other setup problems.
    args = build_parser().parse_args(argv)
    try:
        cases = load_cases(args.tests)
        config = load_config(args.config)
        results = run_cases(cases, args.endpoint, config)
    except EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(render(results, args.endpoint, args.min_pass_rate))
    try:
        write_json(args.output, results, args.endpoint, args.min_pass_rate)
    except OSError as exc:
        print(f"error: cannot write {args.output}: {exc.strerror or exc}", file=sys.stderr)
        return 2
    return 0 if meets_minimum(pass_rate(results), args.min_pass_rate) else 1


if __name__ == "__main__":
    sys.exit(main())
