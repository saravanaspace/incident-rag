# 0007: Refresh the default eval set for the expanded corpus

**Status:** Accepted (2026-12-30)

## Context

The corpus expanded from 30 to 189 approved postmortems, making several
questions in the original 35-question eval set answerable. The old baseline and
retrieval comparison are tied to that original set and a 26-document index, so
changing the set in place would make those results' provenance unclear.

## Decision

- Make a 50-question set the default for `make eval`: 27 factual, 14
  cross-document and 9 unanswerable questions.
- Reclassify four formerly unanswerable questions whose sources are now in the
  corpus, and add factual and cross-document questions grounded in new sources.
- Preserve the exact original question set as
  `eval/eval_set_original_26.json`; leave its baseline and comparison records
  unchanged.
- Record a two-mode retrieval-only result for the expanded set and index. Do
  not imply it measures answer quality, abstention, or judge performance.

## Consequences

- The default eval now exercises representative sources from the expanded
  corpus; it does not have a question for every ingested document.
- Historical results remain comparable to their original set, but are not
  directly comparable to the expanded retrieval-only results.
- A complete answer-level and judge run on 50 questions has a larger provider
  cost and token budget than the historical 35-question run.
