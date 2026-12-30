from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import incident_rag.answer_cache as answer_cache
import incident_rag.telemetry as telemetry
import pytest
from pytest import MonkeyPatch


@pytest.fixture(autouse=True)
def isolate_telemetry_storage(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> Iterator[None]:
    telemetry._reset_for_tests()
    monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "INFO")
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(tmp_path / "telemetry"))
    yield
    telemetry._reset_for_tests()


@pytest.fixture(autouse=True)
def isolate_answer_cache(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(answer_cache, "CACHE_DIR", tmp_path / "answer-cache")
    monkeypatch.delenv("ANSWER_CACHE", raising=False)
