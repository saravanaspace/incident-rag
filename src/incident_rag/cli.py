"""Command-line interface: answer one question through the shared pipeline."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from openai import OpenAIError

from incident_rag.pipeline import AnswerResult, answer_question, format_metrics


def format_result(result: AnswerResult) -> str:
    if result.abstained:
        return f"Abstained: {result.answer}\n\n{format_metrics(result)}"
    lines = [f"Answer: {result.answer}", "", "Sources:"]
    lines.extend(f"[{citation.number}] {citation.describe()}" for citation in result.citations)
    lines.extend(["", format_metrics(result)])
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="A question about the indexed postmortems")
    args = parser.parse_args(argv)
    try:
        result = answer_question(args.question)
    except (ValueError, RuntimeError, OpenAIError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(format_result(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
