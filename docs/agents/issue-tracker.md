# Issue tracker: Local Markdown

Issues and feature specs live as Markdown files in `.scratch/`.

## Conventions

- Use one directory per feature: `.scratch/<feature-slug>/`.
- Put the feature spec at `.scratch/<feature-slug>/spec.md`.
- Put implementation issues in `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, one issue per file.
- Append discussion to each issue under `## Comments`.

## Tracker operations

- To publish an issue or spec, create the appropriate file under `.scratch/<feature-slug>/`.
- To fetch a referenced issue, read its file path or the file identified by its number.
- For wayfinding, use `.scratch/<effort>/map.md` as the map and numbered child issue files under `.scratch/<effort>/issues/`. Child issues may use `Type:` (`research`, `prototype`, `grilling`, or `task`), `Status:` (`claimed` or `resolved`), and `Blocked by:` fields. Claim by setting `Status: claimed`; resolve by adding an `## Answer`, setting `Status: resolved`, and recording a context pointer in the map.

## Resolving an issue

Before setting `Status: resolved`:

1. Check each acceptance criterion against evidence (a test, a command's output, a screenshot) rather than ticking by judgment.
2. Write the `## Answer`: what changed, how each criterion was verified, and any manual results.
3. Tick the boxes. A box deferred to another issue stays unticked and says "tracked in issue NN".
4. Add the issue to its `map.md` with a context pointer to every file that implements it, including tests.
5. Refresh the spec's status header if the effort's state changed.

`make test` enforces the `## Answer`, unchecked-box and map-link rules, checks
that map links resolve, and validates table column counts and required cells
(`tests/test_project.py`). Ticket tables must retain their delivery description
and linked implementation context. List-based maps remain supported. Do the rest
by hand, in the same commit as the code, not as a follow-up turn.

## Changing a spec

If code or a decision contradicts the approved spec, update `spec.md` in the same commit and tell the user what changed. Record a dropped or relaxed constraint, or a provider change, as an ADR in `docs/adr/`. Do not silently override the spec or `prompt.md`. When the user says to use best judgment, decide without asking and list those decisions in the final summary.
