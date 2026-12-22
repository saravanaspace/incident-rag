# 04: Add an "Act as user" selector to the UI

**What to build:** The Ask tab lets a tester pick which user to ask as, and says plainly that this is a simulation. Spec: [spec.md](../spec.md).

**Blocked by:** 02

**Status:** resolved

- [x] An "Act as user" selector on the Ask tab lists the users named in the manifest plus "(no user)", defaulting to a valid `INCIDENT_RAG_USER` when set, otherwise "(no user)".
- [x] A caption says the selector is a test simulation, not authentication or a production security boundary.
- [x] The selected user is passed to `answer_question`; the UI contains no filtering logic, and each question is still answered independently, and switching user clears the display-only history.
- [x] A manual walkthrough with headless Chromium shows the same question giving different results for a permitted user, another user and no user; screenshots are saved under `docs/evidence/` (per `docs/agents/verification.md`). Retrieval used the real local index; generation used a localhost-only mock, not a live provider.
- [x] Render tests in `tests/test_cli_ui.py` cover the selector, the caption and the user being forwarded. `make test` passes offline.

## Answer

Implemented the Ask-tab selector using manifest user names, exact environment-default
matching, and a distinct no-user value (`None`). Only the shared pipeline receives
the selected user; the UI does not filter retrieved evidence. Switching users
discards the display history, including citations and chunk panels. The Eval
results renderer is unchanged by this ticket. README and glossary explain the
simulation and history behavior.

AppTest covers manifest-derived, deduplicated options; missing, valid, unknown and
case-mismatched defaults; the simulation caveat; selected-user/`None` forwarding;
independent questions; and clearing history when switching between named users,
to no user, and back. After integrating ticket 03, focused CLI/UI tests: 21 passed.
For this follow-up, `make test`: 248 passed; strict mypy passed (24 source files).
`git diff --check` passed. Both local servers were stopped after verification;
the temporary mock server script was removed.

### Manual evidence — real retrieval, local mock generation

The first attempt using the configured real API key returned `401 - Invalid API
Key` for Alice and Bob. **No live-provider smoke test passed.** To avoid another
external call with the invalid key, the walkthrough used a local-only mock
generator; the screenshots below replace the earlier provider-error captures.

On 2026-12-18, removed this worktree's `.env` symlink and started `make ui` on port
8514 with `OPENAI_API_KEY=dummy`,
`OPENAI_BASE_URL=http://127.0.0.1:8515/v1`, and
`OPENAI_GENERATION_MODEL=local-mock`. Only the approved ignored `data` symlink
pointed to the existing shared Chroma index. The real shared retrieval pipeline,
manifest ACLs, embeddings and Chroma retrieval were unchanged; no ingestion or
index update commands were run. Embeddings used the cached model in offline mode.

The local OpenAI-compatible mock bound only to `127.0.0.1`. It inspected the
generation prompt for the Cloudflare leap-second source URL, returned a harmless
paraphrased answer with the matching citation number when present, and returned
`INSUFFICIENT_EVIDENCE` otherwise. It did not log prompts or excerpts: only an
in-memory request count and evidence-presence booleans were inspected. No external
generation provider was called, and browser requests to external hosts were
blocked. The Alice answer explicitly says “Local mock generator (test only)”;
named-user estimated cost is unavailable rather than a real-provider estimate.

Local Playwright drove headless Chromium and submitted the same question for each
selection:
“How did the leap second affect Cloudflare's DNS?”

- [Alice screenshot](../../../docs/evidence/phase3-04-ask-alice.png):
  the real retrieved evidence contained the permitted Cloudflare source; the
  local mock returned a cited, clearly labelled test answer.
- [Bob screenshot](../../../docs/evidence/phase3-04-ask-bob.png):
  the real retrieved evidence and generation prompt contained no Cloudflare
  leap-second source; the mock returned `INSUFFICIENT_EVIDENCE`, displayed as the
  normal cautious abstention with no restricted citation.
- [No-user screenshot](../../../docs/evidence/phase3-04-ask-no-user.png):
  the shared pipeline returned the cautious abstention before generation, with
  zero generation time and zero estimated cost. The mock request count remained
  unchanged.

All three screenshots were saved locally and visually checked: the selector and
simulation caption are visible, Retrieved chunks is collapsed, and no credentials,
errors, 401 messages or corpus excerpts are visible. Each user switch cleared all
displayed history before the next question. Switching from no user back to Alice
also cleared the displayed abstention and chunk panel without another model call.
The completed walkthrough recorded exactly two mock requests: Cloudflare evidence
present for Alice and absent for Bob; no user made no generation request.

At this point, this closed the UI simulation acceptance using real retrieval and
mock generation, not live-provider answer-quality acceptance. The follow-up live
smoke below later completed the end-to-end AC-6 check.

### Follow-up live-provider smoke

On 2026-12-18, retried the same question after the initial API-key failure:
“How did the leap second affect Cloudflare's DNS?”

- CLI as Alice returned a grounded answer citing the Cloudflare postmortem.
- CLI as Bob returned the cautious abstention.
- CLI with no user returned the cautious abstention with 0.00 seconds generation
  and $0.000000 estimated cost.
- In the live UI, Alice received a cited answer, Bob abstained without a
  Cloudflare citation, and no user abstained before generation. The selector
  change cleared the prior user's history.

Headless Chromium screenshots from the live-provider UI run:
[Alice](../../../docs/evidence/phase3-live-ask-alice.png),
[Bob](../../../docs/evidence/phase3-live-ask-bob.png), and
[no user](../../../docs/evidence/phase3-live-ask-no-user.png). The Alice
answer and citation are visible; Bob's and no-user's screenshots show the
cautious abstention. Retrieved chunks remained collapsed. The no-user outcome
shows zero generation time and cost. This follow-up completes AC-6 with a
live-provider UI walkthrough; the earlier mock walkthrough remains as separate
wiring evidence, not a substitute for this smoke.

### Explicit-denial follow-up

The live Bob outcomes and screenshots above record the behavior before the
explicit-denial amendment. The current expected result for a restricted best
match is generic `Access denied.` with no document details. Ticket
[06](./06-explicit-access-denial.md) covers the updated CLI/UI tests and
verification; no replacement live-provider screenshot was captured.
