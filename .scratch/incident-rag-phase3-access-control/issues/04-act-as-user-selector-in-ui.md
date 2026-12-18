# 04: Add an "Act as user" selector to the UI

**What to build:** The Ask tab lets a tester pick which user to ask as, and says plainly that this is a simulation. Spec: [spec.md](../spec.md).

**Blocked by:** 02

**Status:** open

- [ ] An "Act as user" selector on the Ask tab lists the users named in the manifest plus "(no user)", defaulting to `INCIDENT_RAG_USER` when set, otherwise "(no user)".
- [ ] A caption says the selector is a test simulation, not authentication or a production security boundary.
- [ ] The selected user is passed to `answer_question`; the UI contains no filtering logic, and each question is still answered independently, and switching user clears the display-only history.
- [ ] A manual walkthrough with headless Chromium shows the same question giving different results for a permitted user, another user and no user; screenshots are saved under `docs/evidence/` (per `docs/agents/verification.md`).
- [ ] Render tests in `tests/test_cli_ui.py` cover the selector, the caption and the user being forwarded. `make test` passes offline.
