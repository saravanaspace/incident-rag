# 09: Expand corpus from the full Dan Luu list

**What to build:** Include all viable, distinct postmortems from the curated list, without the prior 30-document or per-company caps.

**Status:** resolved

- [x] The ingestion gate requires at least 20 valid entries and has no upper limit.
- [x] Discovery returns all usable, distinct sources by default, keeps an optional limit, and excludes known non-postmortems.
- [x] Every newly included source has valid metadata and a hash; only unique canonical URLs are added.
- [x] The local index contains the expanded corpus, and a second ingestion leaves it unchanged.
- [x] The approved spec, ADR, README, and issue map reflect the new corpus policy.

## Comments

- The user approved including all viable entries from Dan Luu's list and requested more data and publisher diversity.

## Answer

Added unique sources from the reviewed discovery batch, bringing the manifest
and local index to the count `make verify-corpus` reports (the original corpus
had 26 documents; the previous cap was 30). Five entries that are not
postmortems were pruned after review: the Mars Climate Orbiter Wikipedia
article, the Valve Steam and Chromium bug reports, and two status-dashboard
pages (CircleCI, Google) that an earlier review had rejected. Discovery now
excludes them again, and excludes any `wikipedia.org` page. The 26 original
entries are unchanged. `make verify-corpus` reports 184 approved documents: 6
with recorded licenses and 178 with unverified reuse terms. A second
`make ingest` leaves the index unchanged.

Discovery excludes known non-postmortems and pages declared non-English, and
`make test` passes (364 tests), including strict mypy. Manual CLI checks gave
alice and bob a cited answer and a no-user abstention without generation; the
restricted-document denial for bob is covered by `tests/test_corpus.py`.
