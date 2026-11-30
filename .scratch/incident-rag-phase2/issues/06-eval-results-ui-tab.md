# 06: Show the latest eval results in an "Eval results" UI tab

**What to build:** The Streamlit page gains an "Eval results" tab next to "Ask" that renders the latest results file, so a user can see how the system performs without leaving the app. It works on vector-only data now and shows baseline and hybrid side by side once both exist. Bundle A.

**Blocked by:** 03: Score vector retrieval with hit rate and MRR (retrieval-only eval). Richer once 04 and 05 land, but not gated by them.

**Status:** resolved

- [x] The page has two tabs, "Ask" and "Eval results"; "Ask" behaviour is unchanged.
- [x] A loader in the eval module reads the results file; the tab shows a metrics table per mode with question counts, per-category breakdown, per-question results with misses marked, run timestamp, models and modes, and completion status (partial runs clearly marked).
- [x] Judge-based numbers carry the "approximate" label; abstention rates, latency and cost are shown when present in the results.
- [x] When no results file exists the tab shows an empty state telling the user to run `make eval`; an unreadable or malformed file shows a clear message instead of a crash.
- [x] Layout accommodates both modes side by side (a mode absent from the file simply isn't shown). Streamlit default styling.
- [x] If the Streamlit test harness is already used for the page, render tests cover the empty and populated states; otherwise loader tests cover missing, malformed and valid files. A manual walkthrough screenshot is recorded in ticket 10.

## Answer

`ui.py` now has "Ask" (unchanged) and "Eval results" tabs. The loader lives in `src/incident_rag/eval_results.py` (kept separate from `eval.py` so ticket 04 can extend that module freely): `load_results()` reads `data/eval-latest.json`, accepts today's single-mode file or a `modes` mapping for baseline and hybrid, ignores unknown fields and tolerates missing ones. The tab shows run timestamp, modes, models, eval set size, a partial-run warning for any non-`complete` status, a metrics table per mode side by side (nested metrics flattened; any judge number is labelled "approximate"; abstention, latency and cost appear whenever present), and per-question results with `MISS` marked. A missing file shows a `make eval` empty state; an unreadable or malformed file shows an error message.

Verified by Streamlit render tests (empty, malformed, populated two-mode partial run) in `tests/test_cli_ui.py`, a loader test in `tests/test_eval.py`, and `make test`, offline. The manual screenshot is left to ticket 10.
