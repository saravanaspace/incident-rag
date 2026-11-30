"""Single-file Streamlit page; all retrieval and generation lives in the pipeline."""

import streamlit as st
from openai import OpenAIError

from incident_rag import eval_results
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
    if results.models:
        st.caption("Models: " + ", ".join(f"{k}: {v}" for k, v in results.models.items()))
    st.caption(f"Judge-based numbers are {eval_results.APPROXIMATE}, not ground truth.")

    columns = st.columns(len(results.modes) or 1)
    for column, (mode, body) in zip(columns, results.modes.items()):
        with column:
            st.subheader(mode)
            if body["failures"]:
                st.warning(f"{body['failures']} recorded failure(s) in this mode.")
            st.table(
                [
                    {"metric": name, "value": value}
                    for name, value in eval_results.flatten_metrics(body["metrics"]).items()
                ]
            )

    st.subheader("Per question")
    by_id: dict[str, dict[str, str]] = {}
    for mode, body in results.modes.items():
        for question in body["questions"]:
            row = by_id.setdefault(
                str(question.get("id", "?")), {"category": str(question.get("category", ""))}
            )
            row[mode] = eval_results.question_result(question)
    if by_id:
        st.table([{"id": qid, **row} for qid, row in by_id.items()])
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
