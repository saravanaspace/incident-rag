# Incident RAG: Searchable source metadata

**Status:** Implemented (2026-12-30)
**Scope:** Make source title/company searchable through the existing hybrid
retrieval mode without changing vector-only behavior or access policy.

## Problem

The index stores title and company on each chunk, but keyword retrieval searched
only chunk text. A question naming a source/company could therefore miss when
that name was absent from the postmortem body or when body matches displaced
the metadata match from the fixed result set.

## Requirements

- Hybrid keyword retrieval considers chunk text and source title/company.
- Metadata matches are ordered ahead of body-only keyword matches.
- Metadata-based results obey the same permitted-source filter as other
  retrieval candidates.
- The change needs no re-ingestion, new store or additional retrieval setting.
- Vector-only results and no-user behavior remain unchanged.
