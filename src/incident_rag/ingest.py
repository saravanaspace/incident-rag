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
from openai import OpenAI, OpenAIError

from incident_rag import paths
from incident_rag.corpus import CandidateDocument, SourceFormat, content_hash, require_ingestion_enabled
from incident_rag.discover import fetch, html_to_markdown
from incident_rag.pipeline import chunk_text, embedding_model, open_collection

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
    if path.exists():
        return path.read_bytes().decode("utf-8")  # read_text would normalize CRLF
    source = fetch_source(document.fetch_url or document.source_url)
    text = (
        html_to_markdown(source.text)[1]
        if document.format == SourceFormat.HTML
        else source.text
    )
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


def _embed(client: OpenAI, texts: Sequence[str]) -> list[list[float]]:
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        response = client.embeddings.create(
            model=embedding_model(),
            input=list(texts[start : start + EMBEDDING_BATCH_SIZE]),
        )
        embeddings.extend(
            list(item.embedding) for item in sorted(response.data, key=lambda d: d.index)
        )
    if len(embeddings) != len(texts):
        raise RuntimeError("Embedding provider returned the wrong number of embeddings")
    return embeddings


def ingest(
    documents: Sequence[CandidateDocument],
    *,
    collection: Collection,
    client: OpenAI,
    load: Callable[[CandidateDocument], str] = load_text,
) -> IngestSummary:
    added = unchanged = chunks_added = 0
    drifted: list[str] = []
    for document in documents:
        text = load(document)
        text_hash = content_hash(text)
        if text_hash != document.content_sha256:
            drifted.append(document.source_url)
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError(f"{document.source_url} has no text to index")
        ids = [f"{_url_key(document.source_url)}-{text_hash[:16]}-{i}" for i in range(len(chunks))]
        existing = collection.get(where={"source_url": document.source_url}, include=[])["ids"]
        if set(existing) == set(ids):
            unchanged += 1
            continue
        # Embed before deleting so a provider failure leaves the old chunks intact.
        embeddings = _embed(client, chunks)
        if existing:
            collection.delete(ids=existing)
        collection.add(
            ids=ids,
            embeddings=embeddings,  # type: ignore[arg-type]
            documents=chunks,
            metadatas=[chunk_metadata(document, text_hash, i) for i in range(len(chunks))],
        )
        added += 1
        chunks_added += len(chunks)

    approved_urls = {document.source_url for document in documents}
    stored = collection.get(include=["metadatas"])
    stale_ids = [
        chunk_id
        for chunk_id, metadata in zip(stored["ids"], stored["metadatas"] or [], strict=False)
        if metadata.get("source_url") not in approved_urls
    ]
    if stale_ids:
        collection.delete(ids=stale_ids)
    removed = len(
        {
            metadata["source_url"]
            for metadata in (stored["metadatas"] or [])
            if metadata.get("source_url") not in approved_urls
        }
    )
    return IngestSummary(added, unchanged, removed, chunks_added, tuple(drifted))


def main() -> int:
    try:
        documents = require_ingestion_enabled()
        client = OpenAI()
        summary = ingest(documents, collection=open_collection(create=True), client=client)
    except (RuntimeError, ValueError, OSError, OpenAIError) as error:
        print(f"error: {error}", file=sys.stderr)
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
