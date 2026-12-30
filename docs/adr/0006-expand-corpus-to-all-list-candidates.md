# 0006: Expand the local corpus to all viable list candidates

**Status:** Accepted (2026-12-30)

## Context

The corpus had reached its 30-document maximum, while Dan Luu's curated list
contains many additional incident reports from distinct publishers. The user
requested all viable entries to increase corpus size and publisher diversity.

## Decision

- Remove the 30-document maximum; retain the 20-document minimum for ingestion.
- Discover all usable links from incident categories by default, round-robin
  across categories without a per-company cap.
- Keep candidates separate from the reviewed manifest. Add only unique sources
  with valid metadata and usable English Markdown or HTML-to-Markdown content.
- Exclude sources known not to be postmortems: Wikipedia articles (any
  `wikipedia.org` host), status dashboards reviewed and rejected, RFC 789,
  a vendor blog post, and bug reports such as the Valve Steam issue (which has
  no official postmortem) and a Chromium issue. Exclude pages declared in a
  non-English language.
- Keep unknown-license source text and the vector index local and uncommitted,
  as required by [ADR 0001](0001-drop-license-eligibility-for-local-prototype.md).

## Consequences

- A full discovery and ingestion run can take longer and use more local disk and
  embedding time than the original 26-document corpus (the previous cap was 30).
- Historical evaluation results describe the prior corpus and are not directly
  comparable to results from the expanded corpus.
- The ingestion gate no longer rejects a valid corpus for exceeding a size cap.
