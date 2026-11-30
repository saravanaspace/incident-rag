# 01: Add README consistency checks

**What to build:** Extend the repo-consistency tests (the single Phase 4 seam) so the README cannot drift from the repository. Write them first; they may fail against today's README for the missing sections, and that is the red state tickets 02 to 04 turn green. Bundle A.

**Blocked by:** none

**Status:** ready-for-agent

- [ ] A test requires the README to have sections for setup, architecture, evaluation results, what failed, tradeoffs and scaling further.
- [ ] A test checks every relative link and image target in the README exists in the repository.
- [ ] A test checks every `make` target named in the README exists in the Makefile.
- [ ] A test checks every environment variable in the README configuration table is read by `src/` (the primary check; `.env.example` alone does not satisfy it, so `OPENAI_MAX_RETRIES` and the `EVAL_*` settings are covered), and every variable in `.env.example` appears in the README.
- [ ] A test checks the architecture diagram is a Mermaid block whose text names the shared pipeline, CLI, UI, eval, index and generation provider. This is a presence check only; the connections and the local/remote boundary are reviewed on the rendered diagram (spec AC-2).
- [ ] A test checks every README image has non-empty alt text and is at most 150 KB.
- [ ] A test compares every marked README evaluation figure (hit rate, MRR, per-category values, abstention and false-abstention rates, cross-document source coverage, latency, cost) with the committed baseline and comparison records, using the spec's marker format `<figure> <!-- fig:<baseline|comparison> <dotted.path> -->`. It resolves the path (baseline hit rate and MRR under `metrics`; abstention, latency, cost and tokens under `answers.metrics`), rounds half-up (`Decimal(str(value))`) to the decimals of the figure shown, and compares integers exactly. It fails on a path that does not resolve. The ±0.02 hybrid MRR variance is prose and is not tested.
- [ ] Tests are offline, read only committed files and pass or fail on drift, not on rewording. The Answer records the failing output seen locally before 02 to 04 land. The checks are written first and seen failing locally, but the pre-push hook runs `make test`, so commit them together with 02 to 04 (one integration branch) and never leave a commit on the branch that breaks `make test`.
