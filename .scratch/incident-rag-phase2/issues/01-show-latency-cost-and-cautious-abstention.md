# 01: Show latency, estimated cost and a cautious abstention on every answer

**What to build:** Every answer in the CLI and the UI shows how long it took (retrieval and generation reported separately) and an estimated USD cost, including abstentions. When evidence is insufficient the app says "I couldn't find this in the corpus", worded so it says the retrieved postmortems do not support an answer, not that the incident does not exist. Bundle A (build with 02–06 on one integration branch).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The shared answer function returns total latency, with retrieval time and generation time reported separately.
- [x] The estimated cost is computed from provider-reported token usage and per-million-token input and output prices read from environment variables, with documented defaults for the default generation model (verified against the provider's current price list).
- [x] Cost is clearly labelled an estimate and shows "unavailable" (never zero) when usage or prices are missing; an abstention that skipped generation has zero generation cost.
- [x] The abstention message is replaced by the cautious wording in the pipeline, so it appears in both the CLI and the UI; the abstention rule itself (token or no cited source) is unchanged.
- [x] The CLI prints latency and estimated cost after answers and after abstentions; the UI "Ask" tab shows them too and keeps independent questions, display-only history and the retrieved chunks panel with scores.
- [x] Existing Phase 1 tests that assert the old abstention message are updated; new tests cover cost from mocked usage and prices, "unavailable" cost, latency fields, and the new message. `make test` passes offline with no credentials.

## Answer

`answer_question` now returns `latency_seconds`, `retrieval_seconds`,
`generation_seconds` and `cost_usd` ([pipeline](../../../src/incident_rag/pipeline.py)).
Cost comes from provider-reported token usage and `OPENAI_INPUT_PRICE_PER_M` /
`OPENAI_OUTPUT_PRICE_PER_M`. Defaults are $0.15 / $0.60 per million tokens for
`openai/gpt-oss-120b`, verified against Groq's model page on 2026-11-30; they
apply only to that model. Missing usage or prices give `None`, shown as
"unavailable"; an abstention that skipped generation costs 0. The abstention
message is now "I couldn't find this in the corpus. The retrieved postmortems
do not support an answer; that does not mean the incident does not exist."
The abstention rule is unchanged. The CLI and the UI print the same metrics
line via `format_metrics`. Tests: `tests/test_pipeline.py`, `tests/test_cli_ui.py`.
The UI has no tabs yet; the "Ask" tab arrives with ticket 06.
