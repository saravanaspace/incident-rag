# 04: Add an "Act as user" selector to the UI

**What to build:** The Ask tab lets a tester pick which user to ask as, and says plainly that this is a simulation. Spec: [spec.md](../spec.md).

**Blocked by:** 02

**Status:** claimed

- [x] An "Act as user" selector on the Ask tab lists the users named in the manifest plus "(no user)", defaulting to a valid `INCIDENT_RAG_USER` when set, otherwise "(no user)".
- [x] A caption says the selector is a test simulation, not authentication or a production security boundary.
- [x] The selected user is passed to `answer_question`; the UI contains no filtering logic, and each question is still answered independently, and switching user clears the display-only history.
- [ ] A manual walkthrough with headless Chromium shows the same question giving different results for a permitted user, another user and no user; screenshots are saved under `docs/evidence/` (per `docs/agents/verification.md`).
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
to no user, and back. Focused tests: 19 passed. `make test`: 241 passed and strict
mypy passed (24 source files). `git diff --check` passed.

### Manual evidence — blocked, not accepted

On 2026-12-18, started `make ui` on port 8514 in this worktree using only the
approved ignored `.env` and `data` symlinks. No ingestion or index updates were run.
Local Playwright drove headless Chromium and submitted the same question:
“How did the leap second affect Cloudflare's DNS?”

- [Alice screenshot](../../../docs/evidence/phase3-04-ask-alice.png):
  generation failed with `401 - Invalid API Key`.
- [Bob screenshot](../../../docs/evidence/phase3-04-ask-bob.png):
  generation also failed with `401 - Invalid API Key`; the expected abstention
  could not be verified.
- [No-user screenshot](../../../docs/evidence/phase3-04-ask-no-user.png):
  the cautious abstention appeared with zero generation time and zero estimated
  cost.

All three screenshots were saved locally and visually checked: the selector and
simulation caption are visible, no credentials or corpus excerpts are shown, and
the no-user Retrieved chunks panel is collapsed (named-user errors have no panel).
For the error screenshots, the submitted question was re-entered as an unsent
draft so the attempted question is visible beside the error. A live switch from
no user back to Alice cleared the displayed abstention and chunk panel.

**Remaining blocker for parent follow-up:** provide a working generation credential
in the gitignored environment, rerun the same question for all three selections,
and replace the Alice/Bob error screenshots with a supported Alice answer and
Bob's cautious abstention. Until then this ticket remains **claimed** and the
manual acceptance checkbox stays unticked.
