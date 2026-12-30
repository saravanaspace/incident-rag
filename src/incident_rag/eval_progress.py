"""Saved eval progress: completed stages per run fingerprint, plus daily token usage per model."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from incident_rag import pipeline

PROGRESS_VERSION = 1
STAGES = ("retrieval", "answers", "judgements")


def fingerprint(parts: dict[str, Any]) -> str:
    payload = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()  # provider allowances reset at UTC midnight


def _citation_dict(c: pipeline.Citation) -> dict[str, Any]:
    return {"title": c.title, "company": c.company, "source_url": c.source_url, "number": c.number}


def chunk_to_dict(chunk: pipeline.RetrievedChunk) -> dict[str, Any]:
    return {"text": chunk.text, "score": chunk.score, "citation": _citation_dict(chunk.citation)}


def chunk_from_dict(data: dict[str, Any]) -> pipeline.RetrievedChunk:
    return pipeline.RetrievedChunk(
        data["text"], data["score"], pipeline.Citation(**data["citation"])
    )


def answer_to_dict(result: pipeline.AnswerResult) -> dict[str, Any]:
    return {
        "answer": result.answer,
        "abstained": result.abstained,
        "latency_seconds": result.latency_seconds,
        "retrieval_seconds": result.retrieval_seconds,
        "generation_seconds": result.generation_seconds,
        "cost_usd": result.cost_usd,
        "total_tokens": result.total_tokens,
        "cached": result.cached,
        "citations": [_citation_dict(c) for c in result.citations],
        "retrieved_chunks": [chunk_to_dict(c) for c in result.retrieved_chunks],
    }


def answer_from_dict(data: dict[str, Any]) -> pipeline.AnswerResult:
    return pipeline.AnswerResult(
        answer=data["answer"],
        citations=[pipeline.Citation(**c) for c in data["citations"]],
        retrieved_chunks=[chunk_from_dict(c) for c in data["retrieved_chunks"]],
        abstained=data["abstained"],
        latency_seconds=data["latency_seconds"],
        retrieval_seconds=data["retrieval_seconds"],
        generation_seconds=data["generation_seconds"],
        cost_usd=data["cost_usd"],
        total_tokens=data["total_tokens"],
        cached=bool(data.get("cached", False)),
    )


class ProgressStore:
    """Runs are kept side by side by fingerprint; only a matching fingerprint is resumed."""

    def __init__(self, path: Path | None, run_fingerprint: str, *, fresh: bool = False) -> None:
        self._path = path
        self._data = self._load()
        if fresh:
            self._data["runs"] = {}  # token usage stays: the provider's allowance is unaffected
        self.resumed = run_fingerprint in self._data["runs"]
        self._run = self._data["runs"].setdefault(
            run_fingerprint,
            {"created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "modes": {}},
        )
        self._save()

    @property
    def persistent(self) -> bool:
        return self._path is not None

    def _load(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"version": PROGRESS_VERSION, "runs": {}, "usage": {}}
        if self._path is None or not self._path.exists():
            return empty
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty
        if (
            not isinstance(data, dict)
            or data.get("version") != PROGRESS_VERSION
            or not isinstance(data.get("runs"), dict)
            or not isinstance(data.get("usage"), dict)
        ):
            return empty
        return data

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._data) + "\n", encoding="utf-8")
        os.replace(temporary, self._path)

    def _stage(self, mode: str, stage: str) -> dict[str, Any]:
        stages = self._run["modes"].setdefault(mode, {})
        stage_data: dict[str, Any] = stages.setdefault(stage, {})
        return stage_data

    def get(self, mode: str, stage: str, question_id: str) -> dict[str, Any] | None:
        found: dict[str, Any] | None = self._stage(mode, stage).get(question_id)
        return found

    def put(self, mode: str, stage: str, question_id: str, payload: dict[str, Any]) -> None:
        self._stage(mode, stage)[question_id] = payload
        self._save()

    def tokens_used_today(self, model: str) -> int:
        return int(self._data["usage"].get(_today(), {}).get(model, 0))

    def add_tokens(self, model: str, tokens: int) -> None:
        if tokens <= 0:
            return
        today = self._data["usage"].get(_today(), {})
        today[model] = int(today.get(model, 0)) + tokens
        self._data["usage"] = {_today(): today}
        self._save()
