# 01: Add README consistency checks

**What to build:** Extend the repo-consistency tests (the single Phase 4 seam) so the README cannot drift from the repository. Write them first; they may fail against today's README for the missing sections, and that is the red state tickets 02 to 04 turn green. Bundle A.

**Blocked by:** none

**Status:** resolved

- [x] A test requires the README to have sections for setup, architecture, evaluation results, what failed, tradeoffs and scaling further.
- [x] A test checks every relative link and image target in the README exists in the repository.
- [x] A test checks every `make` target named in the README exists in the Makefile.
- [x] A test checks every environment variable in the README configuration table is read by `src/` (the primary check; `.env.example` alone does not satisfy it, so `OPENAI_MAX_RETRIES` and the `EVAL_*` settings are covered), and every variable in `.env.example` appears in the README.
- [x] A test checks the architecture diagram is a Mermaid block whose text names the shared pipeline, CLI, UI, eval, index and generation provider. This is a presence check only; the connections and the local/remote boundary are reviewed on the rendered diagram (spec AC-2).
- [x] A test checks every README image has non-empty alt text and is at most 150 KB.
- [x] A test compares every marked README evaluation figure (hit rate, MRR, per-category values, abstention and false-abstention rates, cross-document source coverage, latency, cost) with the committed baseline and comparison records, using the spec's marker format `<figure> <!-- fig:<baseline|comparison> <dotted.path> -->`. It resolves the path (baseline hit rate and MRR under `metrics`; abstention, latency, cost and tokens under `answers.metrics`), rounds half-up (`Decimal(str(value))`) to the decimals of the figure shown, and compares integers exactly. It fails on a path that does not resolve. The ±0.02 hybrid MRR variance is prose and is not tested.
- [x] Tests are offline, read only committed files and pass or fail on drift, not on rewording. The Answer records the failing output seen locally before 02 to 04 land. The checks are written first and seen failing locally, but the pre-push hook runs `make test`, so commit them together with 02 to 04 (one integration branch) and never leave a commit on the branch that breaks `make test`.

## Answer

Added `tests/test_readme.py` (the repo-consistency seam, as a sibling module so the helpers sit beside their self-tests). No change to `README.md` or `src/`. The checks are offline, read committed files only and compare the README with the repository, not its wording.

Real-README tests (each criterion in order):

- `test_readme_has_the_required_sections_in_spec_order`: level 1 or 2 headings matching setup (or quick start), architecture, evaluation results, what failed, tradeoffs, scaling further, in that order.
- `test_readme_relative_links_and_images_exist`: every relative link, image, reference definition and HTML `src`/`href` resolves (fragments and queries stripped; code, `http(s):`, `mailto:` and `#anchor` ignored).
- `test_readme_make_targets_exist_in_the_makefile`: every `make <target>` in a code block or inline code is a Makefile target.
- `test_readme_config_table_variables_are_read_by_src`: every backticked variable in the first column of a table under a Configuration heading appears as a quoted string in `src/**/*.py` (so `OPENAI_MAX_RETRIES` and `EVAL_*` are covered; `.env.example` does not count).
- `test_env_example_variables_appear_in_the_readme`: every variable in `.env.example` (including the commented `# RETRIEVAL_MODE=`) appears as a whole word in the README.
- `test_readme_architecture_diagram_is_mermaid_naming_the_components`: one fenced `mermaid` block names shared pipeline, CLI, UI, eval, index and generation provider (presence only; connections and the local/remote boundary stay a rendered review, AC-2).
- `test_readme_images_have_alt_text_and_stay_small`: every image has non-blank alt text, is a committed file and is at most 150 KB.
- `test_readme_evaluation_figures_match_the_committed_records`: every `<figure> <!-- fig:<baseline|comparison> <dotted.path> -->` is resolved in the record, rounded half-up (`Decimal(str(value))`) to the figure's decimals (integers exactly), and fails on a path that does not resolve, an unknown alias, a non-number or a malformed marker. It also requires the figures the spec lists to be marked (`REQUIRED_FIGURES`).

Helper self-tests on synthetic text (green independent of the README): sections, links and images, link resolution, image checks, make targets, config table parsing, env name checks, diagram detection, marker parsing, dotted-path resolution, half-up rounding (0.125 to 0.13, 0.285 to 0.29, where `round` differs), figure comparison and the required-figure set against the committed records.

Verification: `uv run pytest tests/test_readme.py` runs 21 tests; the 13 self-tests, links, make targets, config variables, `.env.example` and images tests pass. `uv run mypy src tests` is clean (strict). A conforming README simulated in memory (sections in order, a Mermaid diagram, marked figures rounded from the records) produced no problems from the section, diagram, figure and link checks.

Failing output seen locally before tickets 02 to 04 (the intended red state, against the README at `b189882`):

```
FAILED tests/test_readme.py::test_readme_has_the_required_sections_in_spec_order
  missing a top-level (# or ##) section for: architecture
  missing a top-level (# or ##) section for: evaluation results   (today only a ### heading)
  missing a top-level (# or ##) section for: what failed
  missing a top-level (# or ##) section for: tradeoffs
  missing a top-level (# or ##) section for: scaling further
FAILED tests/test_readme.py::test_readme_architecture_diagram_is_mermaid_naming_the_components
  no fenced mermaid block
FAILED tests/test_readme.py::test_readme_evaluation_figures_match_the_committed_records
  19 x "required figure is not marked: <!-- fig:... -->" (11 baseline, 8 comparison; no markers exist yet)
3 failed, 18 passed
```

The last box (commit together with 02 to 04) is met by keeping these red tests on the unpushed integration branch only; nothing is pushed until 02 to 04 turn them green.
