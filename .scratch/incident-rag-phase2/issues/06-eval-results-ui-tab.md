# 06: Show the latest eval results in an "Eval results" UI tab

**What to build:** The Streamlit page gains an "Eval results" tab next to "Ask" that renders the latest results file, so a user can see how the system performs without leaving the app. It works on vector-only data now and shows baseline and hybrid side by side once both exist. Bundle A.

**Blocked by:** 03: Score vector retrieval with hit rate and MRR (retrieval-only eval). Richer once 04 and 05 land, but not gated by them.

**Status:** ready-for-agent

- [ ] The page has two tabs, "Ask" and "Eval results"; "Ask" behaviour is unchanged.
- [ ] A loader in the eval module reads the results file; the tab shows a metrics table per mode with question counts, per-category breakdown, per-question results with misses marked, run timestamp, models and modes, and completion status (partial runs clearly marked).
- [ ] Judge-based numbers carry the "approximate" label; abstention rates, latency and cost are shown when present in the results.
- [ ] When no results file exists the tab shows an empty state telling the user to run `make eval`; an unreadable or malformed file shows a clear message instead of a crash.
- [ ] Layout accommodates both modes side by side (a mode absent from the file simply isn't shown). Streamlit default styling.
- [ ] If the Streamlit test harness is already used for the page, render tests cover the empty and populated states; otherwise loader tests cover missing, malformed and valid files. A manual walkthrough screenshot is recorded in ticket 10.
