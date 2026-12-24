"""Fetch, cache, chunk and index the approved postmortems in the local Chroma index.

Ingestion is idempotent: chunk IDs derive from the source URL and the Markdown
text hash, so unchanged documents are skipped, changed ones are replaced, and
documents no longer in the manifest are removed.
"""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chromadb import Collection

from incident_rag import paths, telemetry
from incident_rag.corpus import CandidateDocument, SourceFormat, content_hash, require_ingestion_enabled
from incident_rag.discover import fetch, html_to_markdown
from incident_rag import pipeline
from incident_rag.pipeline import chunk_text, open_collection

EMBEDDING_BATCH_SIZE = 100

Metadata = dict[str, str | int | bool]


@dataclass(frozen=True)
class IngestSummary:
    added: int
    unchanged: int
    removed: int
    chunks_added: int
    drifted: tuple[str, ...]  # Sources whose text no longer matches the manifest hash.


def _url_key(source_url: str) -> str:
    return hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]


def cache_path(document: CandidateDocument) -> Path:
    """Cache files are keyed by the URL that is actually fetched."""
    return paths.SOURCE_CACHE_DIR / f"{_url_key(document.fetch_url or document.source_url)}.md"


def load_text(
    document: CandidateDocument,
    fetch_source: Callable[[str], Any] = fetch,
) -> str:
    """Return the document's Markdown, fetching and caching it on first use."""
    path = cache_path(document)
    with telemetry.operation("ingestion.cache_lookup"):
        cached = path.exists()
    if cached:
        with telemetry.operation("ingestion.cache_read"):
            text = path.read_bytes().decode("utf-8")  # read_text would normalize CRLF
        telemetry.event(
            "operation.reused",
            operation_name="ingestion.cache_read",
            attributes={"reason": "cache_hit"},
        )
        return text
    telemetry.event(
        "operation.skipped",
        operation_name="ingestion.cache_read",
        attributes={"reason": "cache_miss"},
    )
    with telemetry.operation("ingestion.fetch"):
        source = fetch_source(document.fetch_url or document.source_url)
    if document.format == SourceFormat.HTML:
        with telemetry.operation("ingestion.conversion"):
            text = html_to_markdown(source.text)[1]
    else:
        telemetry.event(
            "operation.skipped",
            operation_name="ingestion.conversion",
            attributes={"reason": "not_applicable"},
        )
        text = source.text
    with telemetry.operation("ingestion.cache_write"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return text


def chunk_metadata(document: CandidateDocument, text_hash: str, index: int) -> Metadata:
    """Source metadata stored with every chunk; Chroma does not accept nulls."""
    metadata: Metadata = {
        "title": document.title,
        "company": document.company,
        "source_url": document.source_url,
        "format": document.format.value,
        "content_sha256": text_hash,
        "chunk_index": index,
    }
    optional = {
        "license": document.reuse_terms.license,
        "license_url": document.reuse_terms.license_url,
        "discovery_url": document.discovery_url,
        "fetch_url": document.fetch_url,
    }
    metadata.update({key: value for key, value in optional.items() if value})
    return metadata


def _embed_in_batches(texts: Sequence[str], ordinal: int) -> list[list[float]]:
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + EMBEDDING_BATCH_SIZE]
        with telemetry.operation(
            "ingestion.embedding",
            {"ordinal": ordinal, "batch_size": len(batch)},
        ):
            embeddings.extend(pipeline.embed(batch))
    if len(embeddings) != len(texts):
        raise RuntimeError("Embedder returned the wrong number of embeddings")
    return embeddings


@telemetry.traced("ingestion.run")
def ingest(
    documents: Sequence[CandidateDocument],
    *,
    collection: Collection,
    load: Callable[[CandidateDocument], str] = load_text,
) -> IngestSummary:
    added = unchanged = chunks_added = 0
    drifted: list[str] = []
    for ordinal, document in enumerate(documents, start=1):
        with telemetry.operation("ingestion.document", {"ordinal": ordinal}):
            text = load(document)
            text_hash = content_hash(text)
            if text_hash != document.content_sha256:
                drifted.append(document.source_url)
                telemetry.event(
                    "operation.diagnostic",
                    attributes={"reason": "drifted", "ordinal": ordinal},
                )
            with telemetry.operation("ingestion.chunking"):
                chunks = chunk_text(text)
            if not chunks:
                raise ValueError(f"{document.source_url} has no text to index")
            ids = [
                f"{_url_key(document.source_url)}-{text_hash[:16]}-{i}"
                for i in range(len(chunks))
            ]
            with telemetry.operation("ingestion.index_lookup"):
                existing = collection.get(
                    where={"source_url": document.source_url}, include=[]
                )["ids"]
            if set(existing) == set(ids):
                unchanged += 1
                telemetry.event(
                    "operation.skipped",
                    operation_name="ingestion.embedding",
                    attributes={"ordinal": ordinal, "reason": "unchanged"},
                )
                telemetry.event(
                    "operation.skipped",
                    operation_name="ingestion.index_add",
                    attributes={"ordinal": ordinal, "reason": "unchanged"},
                )
                continue
            # Embed before deleting so a provider failure leaves the old chunks intact.
            embeddings = _embed_in_batches(chunks, ordinal)
            if existing:
                with telemetry.operation(
                    "ingestion.index_delete",
                    {"ordinal": ordinal, "chunk_count": len(existing)},
                ):
                    collection.delete(ids=existing)
            with telemetry.operation(
                "ingestion.index_add",
                {"ordinal": ordinal, "chunk_count": len(ids)},
            ):
                collection.add(
                    ids=ids,
                    embeddings=embeddings,  # type: ignore[arg-type]
                    documents=chunks,
                    metadatas=[
                        chunk_metadata(document, text_hash, i) for i in range(len(chunks))
                    ],
                )
            added += 1
            chunks_added += len(chunks)

    approved_urls = {document.source_url for document in documents}
    with telemetry.operation("ingestion.index_scan"):
        stored = collection.get(include=["metadatas"])
    stale_ids = [
        chunk_id
        for chunk_id, metadata in zip(stored["ids"], stored["metadatas"] or [], strict=False)
        if metadata.get("source_url") not in approved_urls
    ]
    removed = len(
        {
            metadata["source_url"]
            for metadata in (stored["metadatas"] or [])
            if metadata.get("source_url") not in approved_urls
        }
    )
    if stale_ids:
        with telemetry.operation(
            "ingestion.index_delete",
            {"chunk_count": len(stale_ids), "removed_count": removed},
        ):
            collection.delete(ids=stale_ids)
    else:
        telemetry.event(
            "operation.skipped",
            operation_name="ingestion.index_delete",
            attributes={"reason": "not_applicable"},
        )
    summary = IngestSummary(added, unchanged, removed, chunks_added, tuple(drifted))
    telemetry.set_current_attributes(
        {
            "added_count": summary.added,
            "unchanged_count": summary.unchanged,
            "removed_count": summary.removed,
            "drifted_count": len(summary.drifted),
            "added_chunk_count": summary.chunks_added,
            "source_count": len(documents),
        }
    )
    return summary


def main() -> int:
    try:
        telemetry.initialize()
    except telemetry.TelemetryConfigurationError:
        print("error: Telemetry configuration is invalid.", file=sys.stderr)
        return 1
    summary: IngestSummary | None = None
    error_message: str | None = None
    with telemetry.operation("cli.ingestion", expose_id=True) as span:
        try:
            with telemetry.operation("ingestion.validation"):
                documents = require_ingestion_enabled()
            with telemetry.operation("ingestion.index_open"):
                collection = open_collection(create=True)
            summary = ingest(documents, collection=collection)
        except (RuntimeError, ValueError, OSError) as error:
            span.set_outcome("error")
            span.set_error(error)
            error_message = str(error)
    if error_message is not None:
        print(f"error: {error_message}", file=sys.stderr)
        return 1
    if summary is None:
        return 1
    for url in summary.drifted:
        print(
            f"warning: text for {url} no longer matches the manifest content_sha256; "
            "delete its file in data/cache/ to refetch",
            file=sys.stderr,
        )
    print(
        f"Indexed {summary.added} documents ({summary.chunks_added} chunks); "
        f"{summary.unchanged} unchanged; {summary.removed} removed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
