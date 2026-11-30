# 05: Capture UI screenshots (and an optional GIF) and embed them

**What to build:** Verify the existing screenshots against the running UI, retake any that are stale, add an abstention screenshot, embed all of them in the README with captions and alt text, and optionally record a short GIF or WebM of the Ask flow. Human in the loop: needs a Groq key in the gitignored `.env`, a running `make ui` and a browser. Stop the server afterwards.

**Blocked by:** 02: Restructure the README and add the architecture diagram (needs the Screenshots section). The capture itself can start at once.

**Status:** resolved

- [x] Screenshots exist for the Ask tab (answer, numbered sources, latency and estimated cost, Retrieved chunks panel, retrieval mode selector), an abstention in the cautious wording, and the Eval results tab with real results, all matching the current UI.
- [x] Each image is embedded with a one-line caption (what it shows, date) and meaningful alt text, and is at most 150 KB (the budget from 01). `docs/evidence/ui-walkthrough.png` is Phase 1 evidence linked from the Phase 1 map and ticket 07: leave the file in place and do not embed it in the Screenshots section.
- [x] No key, `.env` content, cached source text or index content is visible in any image or recording.
- [x] A GIF or WebM is included only if it is small and adds value; no README section depends on it. If skipped, the Screenshots section says nothing about it.
- [x] The UI server started for capture is stopped; `git status` shows only the intended media.

## Answer

Phase 2's screenshots predate the retrieval mode selector (the Ask tab then had no selector or "Fused rank score"), so all three were retaken on 2026-11-30 against `make ui` (headless Chromium via Playwright, 1100 px wide, quantised to 64 colours) and saved as `docs/evidence/phase4-ask-answer.png`, `phase4-ask-abstention.png` and `phase4-eval-results.png`. `README.md`'s `## Screenshots` section embeds them with alt text and a dated one-line caption. The Phase 1/2 evidence files stay in place and are not embedded.

- **Screenshots match the current UI:** the answer shot (question: "What went negative inside Cloudflare's RRDNS software at the leap second, and what did that cause?", hybrid mode, real Groq call) shows the retrieval mode selector, the answer, numbered source [1], "Latency: 1.77 s ... Estimated cost: $0.000458" and the expanded Retrieved chunks panel with "Fused rank score 0.0328 (not a cosine similarity)". The abstention shot ("What is the best recipe for chocolate chip cookies?") shows "I couldn't find this in the corpus. The retrieved postmortems do not support an answer; that does not mean the incident does not exist." with latency and cost. The Eval results shot shows `data/eval-latest.json` (a retrieval-only run of vector and hybrid over 35 questions, so no answer-level or judge rows; the README's committed records carry the full figures).
- **Embedded, captioned, small:** sizes are 46,498, 15,363 and 36,656 bytes, under the 150 KB budget; `tests/test_readme.py` (alt text, size, committed, links resolve) passes.
- **Nothing sensitive visible:** I viewed every image; no key, `.env` content or index content appears, only the short chunk excerpt the UI normally shows. A capture that rendered stray model glyphs was retaken.
- **GIF/WebM:** skipped, as the criterion allows; the README says nothing about it.
- **Server stopped:** the Streamlit PIDs were killed and `curl` to the port returned no response; `git status` shows only the three images, `README.md` and ticket bookkeeping (`.env` and `data` symlinks were not added).

Verification: `uv run pytest tests/test_readme.py tests/test_project.py` gives 25 passed.
