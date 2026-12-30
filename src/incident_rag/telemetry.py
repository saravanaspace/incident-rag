"""Local, payload-free operational tracing for application workflows."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import math
import os
import re
import secrets
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Iterator, ParamSpec, TypeVar

from incident_rag.paths import DATA_DIR

SCHEMA_VERSION = 1
MAX_RECORD_BYTES = 16 * 1024
MAX_FILE_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 4
_LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
_OUTCOMES = {"success", "abstained", "denied", "error", "partial", "cancelled"}
_ERROR_TYPES = {
    "AccessDeniedError",
    "AccessManifestError",
    "APITimeoutError",
    "APIConnectionError",
    "APIStatusError",
    "EvalSetError",
    "FileNotFoundError",
    "IndexNotReadyError",
    "JSONDecodeError",
    "NotFoundError",
    "OSError",
    "PermissionError",
    "RateLimitError",
    "ResultsMissingError",
    "ResultsUnreadableError",
    "RuntimeError",
    "TimeoutError",
    "ValueError",
}
_ATTRIBUTE_KEYS = {
    "added_count",
    "added_chunk_count",
    "answer_count",
    "answer_cached",
    "answer_cost_usd",
    "answer_reuse_count",
    "answer_tokens",
    "batch_size",
    "candidate_count",
    "category",
    "chunk_count",
    "cost_usd",
    "diagnostic_frames",
    "diagnostic_frames_truncated",
    "drifted_count",
    "duration_ms",
    "error_code",
    "error_type",
    "failure_count",
    "generation_tokens",
    "http_status",
    "ingestion_enabled",
    "judge_cost_usd",
    "judge_count",
    "judge_reuse_count",
    "judge_tokens",
    "mode_count",
    "not_run_count",
    "ordinal",
    "origin",
    "question_count",
    "reason",
    "removed_count",
    "retrieval_mode",
    "retrieval_reuse_count",
    "reuse_count",
    "skipped_count",
    "source_count",
    "stage",
    "token_usage",
    "unchanged_count",
    "user_present",
    "written_count",
}
_ATTRIBUTE_STRINGS: dict[str, set[str]] = {
    "category": {"factual", "cross-document", "unanswerable"},
    "error_code": {
        "application_error",
        "provider_connection",
        "provider_rate_limit",
        "provider_timeout",
        "unexpected_error",
    },
    "error_type": _ERROR_TYPES | {"unexpected_error"},
    "origin": {"saved_progress", "earlier_mode"},
    "reason": {
        "abstained",
        "access_denied",
        "budget_reached",
        "cache_hit",
        "cache_miss",
        "cache_unavailable",
        "empty_results",
        "fetch_failed",
        "invalid_manifest",
        "invalid_access_list",
        "invalid_content_hash",
        "invalid_license",
        "invalid_license_provenance",
        "invalid_metadata",
        "invalid_timestamp",
        "invalid_url",
        "no_permitted_sources",
        "no_retrieved_chunks",
        "not_applicable",
        "noncanonical_source",
        "upstream_failure",
        "duplicate_source",
        "excluded_candidate",
        "unsupported_language",
        "results_missing",
        "results_unreadable",
        "saved_progress",
        "source_unusable",
        "drifted",
        "unchanged",
    },
    "retrieval_mode": {"vector", "hybrid"},
    "stage": {
        "pipeline.access_validation",
        "pipeline.cache_lookup",
        "pipeline.cache_write",
        "pipeline.denial_classification",
        "pipeline.embedding",
        "pipeline.fusion",
        "pipeline.generation",
        "pipeline.index_open",
        "pipeline.keyword_search",
        "pipeline.response_validation",
        "pipeline.vector_retrieval",
        "discovery.candidate",
        "discovery.conversion",
        "discovery.persist",
        "evaluation.answer",
        "evaluation.judge",
        "evaluation.pacing_wait",
        "evaluation.progress_persist",
        "evaluation.results_persist",
        "evaluation.retrieval",
        "ingestion.cache_read",
        "ingestion.conversion",
        "ingestion.embedding",
        "ingestion.index_add",
        "ingestion.index_delete",
    },
}
_logger = logging.getLogger("incident_rag.local_telemetry")
_logger.propagate = False
_logger.setLevel(logging.DEBUG)
_lock = threading.RLock()


class TelemetryConfigurationError(ValueError):
    """Active telemetry configuration is malformed."""


@dataclass(frozen=True)
class _Configuration:
    enabled: bool
    level: str
    log_dir: Path


class _JsonlHandler(logging.Handler):
    def __init__(
        self,
        path: Path,
        *,
        max_bytes: int = MAX_FILE_BYTES,
        backup_count: int = BACKUP_COUNT,
    ) -> None:
        super().__init__(logging.INFO)
        self.path = path
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self.pid = os.getpid()
        self._write_lock = threading.RLock()
        self._fd = self._open()

    def _open(self) -> int:
        return os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)

    def _rollover(self) -> None:
        os.close(self._fd)
        for index in range(self.backup_count, 0, -1):
            destination = Path(f"{self.path}.{index}")
            source = self.path if index == 1 else Path(f"{self.path}.{index - 1}")
            if destination.exists():
                destination.unlink()
            if source.exists():
                os.replace(source, destination)
        self._fd = self._open()

    def _write(self, record: bytes) -> None:
        with self._write_lock:
            size = os.fstat(self._fd).st_size
            if size and size + len(record) > self.max_bytes:
                self._rollover()
            offset = 0
            while offset < len(record):
                offset += os.write(self._fd, record[offset:])

    def emit(self, log_record: logging.LogRecord) -> None:
        try:
            payload = getattr(log_record, "telemetry_payload")
            encoded = _serialize(payload)
            self._write(encoded + b"\n")
            setattr(log_record, "telemetry_written", True)
        except ValueError:
            # An oversized core record is dropped; it is not a sink failure.
            setattr(log_record, "telemetry_written", False)
        except OSError:
            setattr(log_record, "telemetry_written", False)
            _sink_failed(self)

    def close(self) -> None:
        with self._write_lock:
            if self._fd >= 0:
                os.close(self._fd)
                self._fd = -1
        super().close()


@dataclass
class Span:
    operation: str
    trace_id: str | None
    span_id: str | None
    parent_span_id: str | None
    _started_ns: int
    _root: bool
    _recorded_start: bool
    _attributes: dict[str, object]
    _outcome: str = "success"

    @property
    def visible_trace_id(self) -> str | None:
        return self.trace_id if self._recorded_start else None

    def set_outcome(self, outcome: str) -> None:
        if outcome in _OUTCOMES:
            self._outcome = outcome

    def set_attributes(self, attributes: dict[str, object]) -> None:
        self._attributes.update(_safe_attributes(attributes))

    def set_error(self, error: BaseException) -> None:
        seen = _recorded_exceptions.get()
        if error in seen:
            return
        self._attributes.update(_safe_attributes(_error_attributes(error)))
        _recorded_exceptions.set(seen | {error})


_initialized = False
_configuration: _Configuration | None = None
_configuration_error: TelemetryConfigurationError | None = None
_handler: _JsonlHandler | None = None
_status = "uninitialized"
_warning_emitted = False
_context: ContextVar[Span | None] = ContextVar("incident_rag_trace", default=None)
_recorded_exceptions: ContextVar[frozenset[BaseException]] = ContextVar(
    "incident_rag_recorded_exceptions", default=frozenset()
)


def _safe_attributes(attributes: dict[str, object] | None) -> dict[str, object]:
    safe: dict[str, object] = {}
    for key, value in (attributes or {}).items():
        if key not in _ATTRIBUTE_KEYS:
            continue
        if isinstance(value, bool):
            if key in {"user_present", "answer_cached"}:
                safe[key] = value
            elif key == "diagnostic_frames_truncated":
                safe[key] = value
            elif key == "ingestion_enabled":
                safe[key] = value
            continue
        if isinstance(value, int):
            if 0 <= value <= 1_000_000_000_000:
                safe[key] = value
            continue
        if isinstance(value, float):
            if math.isfinite(value) and value >= 0:
                safe[key] = value
            continue
        if isinstance(value, str) and value in _ATTRIBUTE_STRINGS.get(key, set()):
            safe[key] = value
        elif key == "diagnostic_frames" and isinstance(value, list):
            frames = [
                {
                    "module": frame["module"],
                    "function": frame["function"],
                    "line": frame["line"],
                }
                for frame in value
                if isinstance(frame, dict)
                and isinstance(frame.get("module"), str)
                and re.fullmatch(r"incident_rag\.[a-z0-9_]{1,60}", frame["module"])
                and isinstance(frame.get("function"), str)
                and re.fullmatch(r"[A-Za-z0-9_]{1,80}", frame["function"])
                and isinstance(frame.get("line"), int)
                and 0 <= frame["line"] <= 1_000_000_000
            ]
            if frames:
                safe[key] = frames
        elif value is None and key in {
            "answer_cost_usd",
            "answer_tokens",
            "cost_usd",
            "generation_tokens",
            "judge_cost_usd",
            "judge_tokens",
            "token_usage",
        }:
            safe[key] = None
    return safe


def _serialize(payload: dict[str, object]) -> bytes:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    if len(encoded) <= MAX_RECORD_BYTES:
        return encoded
    attrs = payload.get("attributes")
    if isinstance(attrs, dict):
        attrs.pop("diagnostic_frames", None)
        attrs["diagnostic_frames_truncated"] = True
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    if len(encoded) > MAX_RECORD_BYTES:
        raise ValueError("telemetry core record exceeds the configured bound")
    return encoded


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _new_handler(config: _Configuration) -> _JsonlHandler:
    missing: list[Path] = []
    directory = config.log_dir
    while not directory.exists():
        missing.append(directory)
        parent = directory.parent
        if parent == directory:
            break
        directory = parent
    for path in reversed(missing):
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            if not path.is_dir():
                raise
    path = config.log_dir / f"incident-rag-{os.getpid()}-{secrets.token_hex(4)}.jsonl"
    return _JsonlHandler(path)


def _configuration_from_environment() -> _Configuration:
    enabled_value = os.getenv("INCIDENT_RAG_TELEMETRY_ENABLED", "true")
    if enabled_value not in {"true", "false"}:
        raise TelemetryConfigurationError("Telemetry configuration is invalid.")
    if enabled_value == "false":
        return _Configuration(False, "INFO", DATA_DIR / "telemetry")
    level = os.getenv("INCIDENT_RAG_LOG_LEVEL", "INFO")
    if level not in _LEVELS:
        raise TelemetryConfigurationError("Telemetry configuration is invalid.")
    directory = os.getenv("INCIDENT_RAG_LOG_DIR")
    if directory is None:
        log_dir = DATA_DIR / "telemetry"
    elif not directory or "\0" in directory:
        raise TelemetryConfigurationError("Telemetry configuration is invalid.")
    else:
        log_dir = Path(directory)
    return _Configuration(True, level, log_dir)


def initialize() -> bool:
    """Load fixed process settings, without opening files when explicitly disabled."""
    global _initialized, _configuration, _configuration_error, _handler, _status
    with _lock:
        if _initialized:
            if _configuration_error is not None:
                raise _configuration_error
            return _configuration is not None and _configuration.enabled
        try:
            config = _configuration_from_environment()
        except TelemetryConfigurationError as error:
            _configuration_error = error
            _initialized = True
            raise
        _configuration = config
        _initialized = True
        if not config.enabled:
            _status = "disabled"
            return False
        try:
            _handler = _new_handler(config)
        except OSError:
            _status = "unavailable"
            _warn_unavailable()
            return True
        _logger.addHandler(_handler)
        _status = "available"
        return True


def recording_status() -> str:
    initialize()
    return _status


def _warn_unavailable() -> None:
    global _warning_emitted
    if _warning_emitted:
        return
    _warning_emitted = True
    try:
        sys.stderr.write(
            "warning: local telemetry recording unavailable; restart after fixing the log sink\n"
        )
    except OSError:
        pass


def _sink_failed(handler: _JsonlHandler) -> None:
    global _handler, _status
    with _lock:
        if _status == "unavailable":
            return
        _status = "unavailable"
        _logger.removeHandler(handler)
        _handler = None
        try:
            handler.close()
        except OSError:
            pass
        _warn_unavailable()


def _emit(payload: dict[str, object]) -> bool:
    global _handler, _status
    initialize()
    if _status != "available" or _handler is None:
        return False
    if _handler.pid != os.getpid():
        with _lock:
            old_handler = _handler
            if old_handler is not None and old_handler.pid != os.getpid():
                _logger.removeHandler(old_handler)
                old_handler.close()
                try:
                    replacement = _new_handler(_configuration) if _configuration else None
                except OSError:
                    _handler = None
                    _status = "unavailable"
                    _warn_unavailable()
                    return False
                if replacement is None:
                    _handler = None
                    _status = "unavailable"
                    _warn_unavailable()
                    return False
                _handler = replacement
                _logger.addHandler(replacement)
    record = logging.LogRecord(
        _logger.name,
        logging.INFO,
        "",
        0,
        "structured telemetry",
        (),
        None,
    )
    setattr(record, "telemetry_payload", payload)
    _logger.handle(record)
    return getattr(record, "telemetry_written", False)


def _record_level(event_name: str, outcome: str | None) -> str:
    if event_name == "operation.diagnostic":
        return "WARNING"
    return "ERROR" if outcome == "error" else "INFO"


def _record_payload(
    event_name: str,
    span: Span,
    attributes: dict[str, object] | None = None,
    *,
    outcome: str | None = None,
    duration_ms: int | None = None,
) -> dict[str, object]:
    safe_operation = (
        span.operation if re.fullmatch(r"[a-z0-9_.-]{1,80}", span.operation) else "unknown"
    )
    payload: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "timestamp": _timestamp(),
        "level": _record_level(event_name, outcome),
        "event": event_name,
        "operation": safe_operation,
        "trace_id": span.trace_id,
        "span_id": span.span_id,
        "parent_span_id": span.parent_span_id,
    }
    safe = _safe_attributes(attributes)
    if safe:
        payload["attributes"] = safe
    if outcome is not None:
        payload["outcome"] = outcome
    if duration_ms is not None:
        payload["duration_ms"] = duration_ms
    return payload


def _error_attributes(error: BaseException) -> dict[str, object]:
    name = type(error).__name__
    if name == "RateLimitError":
        code = "provider_rate_limit"
    elif name in {"APITimeoutError", "TimeoutError"}:
        code = "provider_timeout"
    elif name == "APIConnectionError":
        code = "provider_connection"
    elif name in _ERROR_TYPES:
        code = "application_error"
    else:
        code = "unexpected_error"
    attributes: dict[str, object] = {
        "error_code": code,
        "error_type": name if name in _ERROR_TYPES else "unexpected_error",
    }
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int) and not isinstance(status_code, bool) and 100 <= status_code <= 599:
        attributes["http_status"] = status_code
    if _configuration is not None and _configuration.level == "DEBUG" and code == "unexpected_error":
        frames = []
        for frame in traceback.extract_tb(error.__traceback__):
            if "/incident_rag/" in frame.filename.replace("\\", "/"):
                module = f"incident_rag.{Path(frame.filename).stem}"
                function = frame.name if re.fullmatch(r"[A-Za-z0-9_]{1,80}", frame.name) else "unknown"
                frames.append({"module": module, "function": function, "line": frame.lineno})
        if frames:
            attributes["diagnostic_frames"] = frames
    return attributes


def _exception_outcome(error: BaseException) -> str:
    if type(error).__name__ == "AccessDeniedError":
        return "denied"
    if isinstance(error, (
        KeyboardInterrupt,
        GeneratorExit,
        asyncio.CancelledError,
        concurrent.futures.CancelledError,
    )):
        return "cancelled"
    return "error"


@contextmanager
def operation(
    name: str,
    attributes: dict[str, object] | None = None,
    *,
    expose_id: bool = False,
) -> Iterator[Span]:
    """Record a correlated operation; nested calls become child spans."""
    initialize()
    parent = _context.get()
    active = _status == "available"
    span = Span(
        name,
        (parent.trace_id if parent is not None else secrets.token_hex(16)) if active else None,
        secrets.token_hex(8) if active else None,
        parent.span_id if parent is not None else None,
        time.perf_counter_ns(),
        parent is None,
        False,
        _safe_attributes(attributes),
    )
    token: Token[Span | None] = _context.set(span)
    exception_token = _recorded_exceptions.set(frozenset()) if span._root else None
    try:
        if active:
            span._recorded_start = _emit(_record_payload("operation.started", span, attributes))
            if span._root and expose_id and span._recorded_start:
                try:
                    sys.stderr.write(f"Trace ID: {span.trace_id}\n")
                except OSError:
                    pass
        try:
            yield span
        except BaseException as error:
            span.set_outcome(_exception_outcome(error))
            if active and span._recorded_start:
                seen = _recorded_exceptions.get()
                error_attributes = {} if error in seen else _error_attributes(error)
                if error not in seen:
                    _recorded_exceptions.set(seen | {error})
                _emit(
                    _record_payload(
                        "operation.finished",
                        span,
                        {**span._attributes, **error_attributes},
                        outcome=span._outcome,
                        duration_ms=max(0, (time.perf_counter_ns() - span._started_ns) // 1_000_000),
                    )
                )
            raise
        else:
            if active and span._recorded_start:
                _emit(
                    _record_payload(
                        "operation.finished",
                        span,
                        span._attributes,
                        outcome=span._outcome,
                        duration_ms=max(0, (time.perf_counter_ns() - span._started_ns) // 1_000_000),
                    )
                )
    finally:
        _context.reset(token)
        if exception_token is not None:
            _recorded_exceptions.reset(exception_token)


def event(
    event_name: str,
    *,
    operation_name: str | None = None,
    attributes: dict[str, object] | None = None,
) -> None:
    """Emit a fixed semantic event on the current span."""
    current = _context.get()
    if current is None or _status != "available":
        return
    if event_name not in {"operation.skipped", "operation.reused", "operation.diagnostic"}:
        return
    # The level filters only extra diagnostics, never lifecycle or skip/reuse records.
    if (
        event_name == "operation.diagnostic"
        and _configuration is not None
        and _LEVELS[_record_level(event_name, None)] < _LEVELS[_configuration.level]
    ):
        return
    event_attributes = dict(attributes or {})
    if operation_name is not None:
        event_attributes["stage"] = operation_name
    _emit(_record_payload(event_name, current, event_attributes))


def set_current_attributes(attributes: dict[str, object]) -> None:
    """Add allowlisted attributes to the operation active in this context."""
    current = _context.get()
    if current is not None:
        current.set_attributes(attributes)


P = ParamSpec("P")
R = TypeVar("R")


def traced(name: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Wrap a public workflow so direct calls own roots and nested calls reuse them."""
    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        @wraps(function)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            with operation(name) as span:
                result = function(*args, **kwargs)
                if getattr(result, "abstained", False) is True:
                    span.set_outcome("abstained")
                elif isinstance(result, dict) and result.get("status") in {
                    "incomplete",
                    "partial",
                }:
                    span.set_outcome("partial")
                return result

        return wrapped

    return decorate


def _reset_for_tests() -> None:
    """Reset process configuration between isolated telemetry tests."""
    global _initialized, _configuration, _configuration_error, _handler, _status, _warning_emitted
    with _lock:
        if _handler is not None:
            _logger.removeHandler(_handler)
            _handler.close()
        _initialized = False
        _configuration = None
        _configuration_error = None
        _handler = None
        _status = "uninitialized"
        _warning_emitted = False
        _context.set(None)
        _recorded_exceptions.set(frozenset())
