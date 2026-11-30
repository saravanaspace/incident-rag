# 01: Show latency, estimated cost and a cautious abstention on every answer

**What to build:** Every answer in the CLI and the UI shows how long it took (retrieval and generation reported separately) and an estimated USD cost, including abstentions. When evidence is insufficient the app says "I couldn't find this in the corpus", worded so it says the retrieved postmortems do not support an answer, not that the incident does not exist. Bundle A (build with 02–06 on one integration branch).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The shared answer function returns total latency, with retrieval time and generation time reported separately.
- [ ] The estimated cost is computed from provider-reported token usage and per-million-token input and output prices read from environment variables, with documented defaults for the default generation model (verified against the provider's current price list).
- [ ] Cost is clearly labelled an estimate and shows "unavailable" (never zero) when usage or prices are missing; an abstention that skipped generation has zero generation cost.
- [ ] The abstention message is replaced by the cautious wording in the pipeline, so it appears in both the CLI and the UI; the abstention rule itself (token or no cited source) is unchanged.
- [ ] The CLI prints latency and estimated cost after answers and after abstentions; the UI "Ask" tab shows them too and keeps independent questions, display-only history and the retrieved chunks panel with scores.
- [ ] Existing Phase 1 tests that assert the old abstention message are updated; new tests cover cost from mocked usage and prices, "unavailable" cost, latency fields, and the new message. `make test` passes offline with no credentials.
