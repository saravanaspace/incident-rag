# 06: Expose independent questions through the Streamlit UI

**What to build:** A minimal local Streamlit page where users can ask questions and inspect the grounded answer, citations, and retrieved evidence for each independent query.

**Blocked by:** 05: Expose the answer pipeline through the CLI

**Status:** resolved

- [x] `make ui` starts one simple Streamlit page using default styling.
- [x] The page displays the answer and title, company, and source URL citations.
- [x] An expandable Retrieved chunks panel displays retrieved text and its score.
- [x] UI code delegates retrieval and generation to the shared pipeline.
- [x] Displayed chat history is visual only; a new question does not use earlier questions or answers as context.

## Answer

Implemented in [`ui.py`](../../../src/incident_rag/ui.py) and tested with
Streamlit's `AppTest` in [`test_cli_ui.py`](../../../tests/test_cli_ui.py)
(answer, citation links, retrieved-chunk scores, abstention warning, and two
independent questions). The server starts and reports healthy. The screenshot
walkthrough needs an indexed corpus and credentials, so it is tracked in
issue 07.
