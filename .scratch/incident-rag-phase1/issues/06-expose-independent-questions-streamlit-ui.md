# 06: Expose independent questions through the Streamlit UI

**What to build:** A minimal local Streamlit page where users can ask questions and inspect the grounded answer, citations, and retrieved evidence for each independent query.

**Blocked by:** 05: Expose the answer pipeline through the CLI

**Status:** ready-for-agent

- [ ] `make ui` starts one simple Streamlit page using default styling.
- [ ] The page displays the answer and title, company, and source URL citations.
- [ ] An expandable Retrieved chunks panel displays retrieved text and its score.
- [ ] UI code delegates retrieval and generation to the shared pipeline.
- [ ] Displayed chat history is visual only; a new question does not use earlier questions or answers as context.
