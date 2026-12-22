"""Command-line interface: answer one question through the shared pipeline."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

from openai import OpenAIError

from incident_rag.corpus import load_manifest_users
from incident_rag.pipeline import (
    RETRIEVAL_MODES,
    AnswerResult,
    answer_question,
    format_metrics,
    retrieval_mode,
)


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
    parser.add_argument(
        "--retrieval-mode",
        choices=RETRIEVAL_MODES,
        help="retrieval mode (default: $RETRIEVAL_MODE, else hybrid)",
    )
    parser.add_argument(
        "--user",
        default=os.getenv("INCIDENT_RAG_USER") or None,
        help="user to act as (default: $INCIDENT_RAG_USER, else no user, who sees nothing)",
    )
    args = parser.parse_args(argv)
    if args.user:
        try:
            if args.user not in load_manifest_users():
                print(
                    f"warning: user {args.user!r} is not in the manifest (matching is "
                    "exact and case-sensitive); nothing is accessible",
                    file=sys.stderr,
                )
        except (OSError, ValueError):
            pass  # retrieval reports an unreadable manifest itself
    try:
        result = answer_question(
            args.question, mode=args.retrieval_mode or retrieval_mode(), user=args.user
        )
    except (ValueError, RuntimeError, OpenAIError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(format_result(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
