"""Single-file Streamlit page; all retrieval and generation lives in the pipeline."""

import os

import streamlit as st
from openai import OpenAIError

from incident_rag import corpus, eval_results
from incident_rag.pipeline import (
    DEFAULT_RETRIEVAL_MODE,
    RETRIEVAL_MODES,
    AnswerResult,
    answer_question,
    format_metrics,
    retrieval_mode,
)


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
            score = (
                f"Fused rank score {chunk.score:.4f} (not a cosine similarity)"
                if result.retrieval_mode == "hybrid"
                else f"Score {chunk.score:.3f}"
            )
            st.caption(
                f"{score} · [{citation.number}] {citation.title} — "
                f"{citation.company} ({citation.source_url})"
            )
            st.text(chunk.text)


def render_eval_results() -> None:
    try:
        results = eval_results.load_results()
    except eval_results.ResultsMissingError:
        st.info("No eval results yet. Run `make eval` to produce them.")
        return
    except eval_results.ResultsUnreadableError as error:
        st.error(f"The eval results file could not be used: {error}. Re-run `make eval`.")
        return

    if not results.complete:
        st.warning(
            f"Partial run (status: {results.status}). Numbers cover only what finished; "
            "rerun `make eval` to complete it."
        )
    st.caption(
        f"Run at {results.timestamp or 'unknown time'} · "
        f"modes: {', '.join(results.modes)} · "
        f"{results.kind or 'unknown kind'} · "
        f"eval set size: {results.eval_set_size if results.eval_set_size is not None else 'unknown'}"
    )
    if results.user:
        st.caption(f"Run as user: {results.user}")
    if results.models:
        st.caption("Models: " + ", ".join(f"{k}: {v}" for k, v in results.models.items()))
    st.caption(f"Judge-based numbers are {eval_results.APPROXIMATE}, not ground truth.")

    st.subheader("Metrics by retrieval mode")
    for mode, body in results.modes.items():
        if body["failures"]:
            st.warning(f"{body['failures']} recorded failure(s) in mode {mode}.")
    rows = eval_results.comparison_rows(results)
    if rows:
        st.table(rows)
    else:
        st.caption("No metrics in this file.")

    st.subheader("Per question")
    question_rows = eval_results.question_rows(results)
    if question_rows:
        st.table(question_rows)
    else:
        st.caption("No per-question results in this file.")


st.title("Incident RAG")
st.caption(
    "Ask about public incident postmortems. Each question is answered "
    "independently; the history below is display only."
)

ask_tab, eval_tab = st.tabs(["Ask", "Eval results"])
with eval_tab:
    render_eval_results()
with ask_tab:
    try:
        manifest = corpus.load_manifest()
        if any(corpus.find_problems(document) for document in manifest):
            raise ValueError("Invalid manifest")
        users = sorted({user for document in manifest for user in document.allowed_users})
    except (OSError, ValueError):
        st.error("The user selector could not load a valid corpus manifest.")
        st.stop()
    user_options = [None, *users]
    default_user = os.environ.get("INCIDENT_RAG_USER")
    user = st.selectbox(
        "Act as user",
        user_options,
        index=user_options.index(default_user) if default_user in users else 0,
        format_func=lambda value: "(no user)" if value is None else value,
    )
    st.caption(
        "Test simulation only, not authentication or a production security boundary."
    )
    if "history_user" not in st.session_state or st.session_state["history_user"] != user:
        st.session_state["history"] = []
    st.session_state["history_user"] = user
    history: list[tuple[str, AnswerResult]] = st.session_state.setdefault("history", [])
    try:
        default_mode = retrieval_mode()
    except ValueError as error:
        st.error(str(error))
        default_mode = DEFAULT_RETRIEVAL_MODE
    mode = st.selectbox(
        "Retrieval mode",
        RETRIEVAL_MODES,
        index=RETRIEVAL_MODES.index(default_mode),
        help="Hybrid fuses BM25 keyword and vector rankings; its chunk scores are rank scores.",
    )
    if question := st.chat_input("Ask a question"):
        try:
            with st.spinner("Searching postmortems..."):
                history.append((question, answer_question(question, mode=mode, user=user)))
        except (ValueError, RuntimeError, OpenAIError) as error:
            st.error(str(error))

    for past_question, past_result in history:
        with st.chat_message("user"):
            st.write(past_question)
        with st.chat_message("assistant"):
            render_result(past_result)
