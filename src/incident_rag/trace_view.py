"""Read local telemetry JSONL and print traces as a readable tree.

Only the allowlisted fields the recorder already wrote are shown; nothing is
reconstructed from application data, and telemetry itself is never started.
"""

import argparse
import json
import os
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from incident_rag.paths import DATA_DIR

LIST_LIMIT = 20
_EVENT_LABELS = {
    "operation.skipped": "skipped",
    "operation.reused": "reused",
    "operation.diagnostic": "diagnostic",
}


def default_log_dir() -> Path:
    directory = os.getenv("INCIDENT_RAG_LOG_DIR")
    return Path(directory) if directory else DATA_DIR / "telemetry"


def _chronological(path: Path) -> tuple[str, int]:
    """Order a stream's rotated backups (highest number is oldest) before its live file."""
    stream, _, backup = path.name.partition(".jsonl")
    return stream, -int(backup[1:]) if backup[1:].isdigit() else 0


def load_records(log_dir: Path) -> list[dict[str, object]]:
    """Read every record, including rotated backups; malformed lines are skipped."""
    records: list[dict[str, object]] = []
    for path in sorted(log_dir.glob("incident-rag-*.jsonl*"), key=_chronological):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and isinstance(record.get("trace_id"), str):
                records.append(record)
    return records


@dataclass
class _Node:
    span_id: str
    operation: str
    started: str
    attributes: dict[str, object] = field(default_factory=dict)
    outcome: str | None = None
    duration_ms: object = None
    events: list[dict[str, object]] = field(default_factory=list)
    children: list["_Node"] = field(default_factory=list)


@dataclass
class TraceSummary:
    trace_id: str
    root_operation: str
    started: str
    outcome: str | None
    duration_ms: object
    span_count: int


def _build(records: Iterable[dict[str, object]]) -> tuple[list[_Node], int]:
    nodes: dict[str, _Node] = {}
    parents: dict[str, object] = {}
    for record in records:
        span_id = str(record.get("span_id"))
        kind = record.get("event")
        attributes = record.get("attributes")
        attributes = attributes if isinstance(attributes, dict) else {}
        if kind == "operation.started":
            nodes[span_id] = _Node(
                span_id, str(record.get("operation")), str(record.get("timestamp")), dict(attributes)
            )
            parents[span_id] = record.get("parent_span_id")
        elif kind == "operation.finished" and span_id in nodes:
            node = nodes[span_id]
            node.attributes.update(attributes)
            node.outcome = str(record.get("outcome"))
            node.duration_ms = record.get("duration_ms")
        elif kind in _EVENT_LABELS and span_id in nodes:
            nodes[span_id].events.append(record)
    roots: list[_Node] = []
    orphans: list[_Node] = []
    for span_id, node in nodes.items():
        parent = nodes.get(str(parents[span_id])) if parents[span_id] else None
        if parent:
            parent.children.append(node)
        elif parents[span_id]:
            orphans.append(node)  # its parent was rotated away
        else:
            roots.append(node)
    return roots + orphans, len(nodes)


def summarize(records: Sequence[dict[str, object]]) -> list[TraceSummary]:
    """One summary per trace, newest first."""
    by_trace: dict[str, list[dict[str, object]]] = {}
    for record in records:
        by_trace.setdefault(str(record["trace_id"]), []).append(record)
    summaries: list[TraceSummary] = []
    for trace_id, items in by_trace.items():
        roots, count = _build(items)
        if not roots:
            continue
        root = roots[0]
        summaries.append(
            TraceSummary(trace_id, root.operation, root.started, root.outcome, root.duration_ms, count)
        )
    # Reversed insertion order breaks same-millisecond ties newest first.
    return sorted(reversed(summaries), key=lambda s: s.started, reverse=True)


def _duration(value: object) -> str:
    if not isinstance(value, (int, float)):
        return "?"
    return f"{value / 1000:.2f}s" if value >= 1000 else f"{value:g}ms"


def _pairs(attributes: dict[str, object]) -> str:
    return " ".join(f"{key}={'null' if value is None else value}" for key, value in attributes.items())


def _event_line(record: dict[str, object]) -> str:
    raw = record.get("attributes")
    attributes = dict(raw) if isinstance(raw, dict) else {}
    stage = attributes.pop("stage", None)
    reason = attributes.pop("reason", None) or attributes.pop("origin", None)
    label = _EVENT_LABELS[str(record["event"])]
    parts = [f"· {label}"]
    if stage:
        parts.append(str(stage))
    if reason:
        parts.append(f"({reason})")
    if attributes:
        parts.append(_pairs(attributes))
    return " ".join(parts)


def _render(node: _Node, prefix: str, last: bool, top: bool, lines: list[str]) -> None:
    marker = "" if top else ("└ " if last else "├ ")
    state = node.outcome or "unfinished"
    detail = _pairs(node.attributes)
    lines.append(
        f"{prefix}{marker}{node.operation}  {state}  {_duration(node.duration_ms)}"
        + (f"  {detail}" if detail else "")
    )
    child_prefix = prefix if top else prefix + ("  " if last else "│ ")
    entries: list[tuple[str, _Node | dict[str, object]]] = [
        (str(r["timestamp"]), r) for r in node.events
    ]
    entries += [(c.started, c) for c in node.children]
    entries.sort(key=lambda entry: entry[0])
    for index, (_, entry) in enumerate(entries):
        is_last = index == len(entries) - 1
        if isinstance(entry, _Node):
            _render(entry, child_prefix, is_last, False, lines)
        else:
            lines.append(f"{child_prefix}{'└ ' if is_last else '├ '}{_event_line(entry)}")


def render_trace(records: Sequence[dict[str, object]], trace_id: str) -> str | None:
    """Indented tree for one trace, or None when the trace has no records."""
    selected = [r for r in records if r["trace_id"] == trace_id]
    roots, _ = _build(selected)
    if not roots:
        return None
    lines = [f"Trace {trace_id}"]
    for root in roots:
        _render(root, "", True, True, lines)
    return "\n".join(lines)


def render_list(summaries: Sequence[TraceSummary], limit: int = LIST_LIMIT) -> str:
    if not summaries:
        return "No traces found."
    lines = [f"{'STARTED (UTC)':<24} {'TRACE ID':<32} {'ROOT':<28} {'OUTCOME':<10} {'TIME':>8} SPANS"]
    for item in summaries[:limit]:
        lines.append(
            f"{item.started:<24} {item.trace_id:<32} {item.root_operation:<28} "
            f"{item.outcome or 'unfinished':<10} {_duration(item.duration_ms):>8} {item.span_count}"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show local telemetry traces as a readable tree.")
    parser.add_argument("trace_id", nargs="?", help="trace ID to show; the latest trace when omitted")
    parser.add_argument("--list", action="store_true", help=f"list the {LIST_LIMIT} most recent traces")
    parser.add_argument("--dir", type=Path, default=None, help="telemetry directory")
    args = parser.parse_args(argv)

    log_dir = args.dir or default_log_dir()
    records = load_records(log_dir)
    summaries = summarize(records)
    if args.list:
        print(render_list(summaries))
        return 0
    trace_id = args.trace_id or (summaries[0].trace_id if summaries else None)
    rendered = render_trace(records, trace_id) if trace_id else None
    if rendered is None:
        print(f"No trace found in {log_dir}.", file=sys.stderr)
        return 1
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
