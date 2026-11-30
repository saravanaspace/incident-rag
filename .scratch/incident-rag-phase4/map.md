# Incident RAG Phase 4 issue map

Spec: [spec.md](./spec.md). Docs-only phase on branch `phase4/docs`. Build 01 to 04 together on one integration branch (Bundle A, test first), then 05 (human in the loop), then 06.

## Bundle A

- [01: Add README consistency checks](./issues/01-readme-consistency-checks.md) (blocked by none)
- [02: Restructure the README and add the architecture diagram](./issues/02-restructure-readme-and-architecture-diagram.md) (blocked by 01)
- [03: Write the Evaluation results section from the committed records](./issues/03-evaluation-results-section.md) (blocked by 01)
- [04: Write "What failed", "Tradeoffs" and "Scaling further"](./issues/04-what-failed-tradeoffs-and-scaling.md) (blocked by 01)

## Gate (human in the loop)

- [05: Capture UI screenshots (and an optional GIF) and embed them](./issues/05-ui-screenshots-and-optional-gif.md) (needs a Groq key; capture can start at once, embedding waits for 02)

## Final

- [06: Final pass and Phase 4 acceptance report](./issues/06-final-pass-and-acceptance-report.md) (blocked by 02, 03, 04, 05)

## Resolved

- [01: Add README consistency checks](./issues/01-readme-consistency-checks.md): `tests/test_readme.py` (README checks and helper self-tests); the README checks stay red until 02 to 04 land.
- [02: Restructure the README and add the architecture diagram](./issues/02-restructure-readme-and-architecture-diagram.md): `README.md` (section order, Mermaid architecture diagram, stubs for 03/04/05) and `tests/test_readme.py` (sections, links, make targets, env vars and diagram checks now pass; the figure check stays red until 03).
- [03: Write the Evaluation results section from the committed records](./issues/03-evaluation-results-section.md): `README.md` (`## Evaluation results`, figures marked against the records), `eval/baselines/vector-baseline.json`, `eval/baselines/comparison-retrieval-only.json`, `eval/eval_set.json`, `GLOSSARY.md` (False abstention, Judge) and `tests/test_readme.py` (the figure check is now green).
- [04: Write "What failed", "Tradeoffs" and "Scaling further"](./issues/04-what-failed-tradeoffs-and-scaling.md): `README.md` (the three sections, with evidence links), `GLOSSARY.md` (*False abstention*, *Judge*) and `tests/test_readme.py` (section order and link checks pass).
- [05: Capture UI screenshots (and an optional GIF) and embed them](./issues/05-ui-screenshots-and-optional-gif.md): `README.md` (`## Screenshots`), `docs/evidence/phase4-ask-answer.png`, `docs/evidence/phase4-ask-abstention.png`, `docs/evidence/phase4-eval-results.png` and `tests/test_readme.py` (alt text, size and link checks); the GIF was skipped.
