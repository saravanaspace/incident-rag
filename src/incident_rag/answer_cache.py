"""Local cache of successful generation responses, keyed by the exact request."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from incident_rag.paths import ANSWER_CACHE_DIR

FORMAT_VERSION = 1
CACHE_DIR = ANSWER_CACHE_DIR
_OFF_VALUES = {"off", "0", "false"}


class CacheError(Exception):
    """The cache could not be read or written; callers fall back to generation."""


@dataclass(frozen=True)
class CachedGeneration:
    answer: str
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None


def enabled() -> bool:
    return os.getenv("ANSWER_CACHE", "").strip().lower() not in _OFF_VALUES


def request_key(base_url: str, model: str, messages: Sequence[Mapping[str, Any]]) -> str:
    """Hash everything that determines the provider request, never the API key."""
    record = {
        "version": FORMAT_VERSION,
        "base_url": base_url,
        "model": model,
        "messages": [dict(message) for message in messages],
    }
    canonical = json.dumps(record, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def load(key: str) -> CachedGeneration | None:
    """Return the stored generation, None on a miss; raise CacheError if unusable."""
    path = CACHE_DIR / f"{key}.json"
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise CacheError("unreadable entry") from error
    try:
        entry = json.loads(raw)
    except ValueError as error:
        raise CacheError("corrupt entry") from error
    if not isinstance(entry, dict) or entry.get("version") != FORMAT_VERSION:
        raise CacheError("unsupported entry")
    answer = entry.get("answer")
    usage = entry.get("usage")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(usage, dict):
        raise CacheError("corrupt entry")
    return CachedGeneration(
        answer=answer,
        prompt_tokens=_optional_int(usage.get("prompt_tokens")),
        completion_tokens=_optional_int(usage.get("completion_tokens")),
        total_tokens=_optional_int(usage.get("total_tokens")),
    )


def store(key: str, model: str, answer: str, usage: Any) -> None:
    """Atomically write one owner-only entry; raise CacheError on any failure."""
    entry = {
        "version": FORMAT_VERSION,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "answer": answer,
        "usage": {
            name: _optional_int(getattr(usage, name, None))
            for name in ("prompt_tokens", "completion_tokens", "total_tokens")
        },
    }
    temporary: str | None = None
    try:
        CACHE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(CACHE_DIR, 0o700)  # mkdir's mode is ignored for an existing directory
        descriptor, temporary = tempfile.mkstemp(dir=CACHE_DIR, suffix=".tmp")  # created 0600
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(entry, handle)
        os.replace(temporary, CACHE_DIR / f"{key}.json")
        temporary = None
    except (OSError, TypeError, ValueError) as error:
        raise CacheError("write failed") from error
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
