# 05: Capture UI screenshots (and an optional GIF) and embed them

**What to build:** Verify the existing screenshots against the running UI, retake any that are stale, add an abstention screenshot, embed all of them in the README with captions and alt text, and optionally record a short GIF or WebM of the Ask flow. Human in the loop: needs a Groq key in the gitignored `.env`, a running `make ui` and a browser. Stop the server afterwards.

**Blocked by:** 02: Restructure the README and add the architecture diagram (needs the Screenshots section). The capture itself can start at once.

**Status:** ready-for-agent

- [ ] Screenshots exist for the Ask tab (answer, numbered sources, latency and estimated cost, Retrieved chunks panel, retrieval mode selector), an abstention in the cautious wording, and the Eval results tab with real results, all matching the current UI.
- [ ] Each image is embedded with a one-line caption (what it shows, date) and meaningful alt text, and is at most 150 KB (the budget from 01). `docs/evidence/ui-walkthrough.png` is Phase 1 evidence linked from the Phase 1 map and ticket 07: leave the file in place and do not embed it in the Screenshots section.
- [ ] No key, `.env` content, cached source text or index content is visible in any image or recording.
- [ ] A GIF or WebM is included only if it is small and adds value; no README section depends on it. If skipped, the Screenshots section says nothing about it.
- [ ] The UI server started for capture is stopped; `git status` shows only the intended media.
