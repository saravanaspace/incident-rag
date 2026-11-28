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
