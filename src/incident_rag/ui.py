"""Single-file Streamlit page; all retrieval and generation lives in the pipeline."""

import streamlit as st
from openai import OpenAIError

from incident_rag.pipeline import AnswerResult, answer_question, format_metrics


def render_result(result: AnswerResult) -> None:
    if result.abstained:
        st.warning(result.answer)
    else:
        st.write(result.answer)
    for citation in result.citations:
        st.markdown(
            f"[{citation.number}] [{citation.title}]({citation.source_url}) — {citation.company}"
        )
    st.caption(format_metrics(result))
    with st.expander("Retrieved chunks"):
        for chunk in result.retrieved_chunks:
            citation = chunk.citation
            st.caption(
                f"Score {chunk.score:.3f} · [{citation.number}] {citation.title} — "
                f"{citation.company} ({citation.source_url})"
            )
            st.text(chunk.text)


st.title("Incident RAG")
st.caption(
    "Ask about public incident postmortems. Each question is answered "
    "independently; the history below is display only."
)

history: list[tuple[str, AnswerResult]] = st.session_state.setdefault("history", [])
if question := st.chat_input("Ask a question"):
    try:
        with st.spinner("Searching postmortems..."):
            history.append((question, answer_question(question)))
    except (ValueError, RuntimeError, OpenAIError) as error:
        st.error(str(error))

for past_question, past_result in history:
    with st.chat_message("user"):
        st.write(past_question)
    with st.chat_message("assistant"):
        render_result(past_result)
