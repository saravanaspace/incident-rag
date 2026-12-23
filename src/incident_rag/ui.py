"""Single-file Streamlit page; all retrieval and generation lives in the pipeline."""

import os
from dataclasses import dataclass

import streamlit as st
from openai import OpenAIError

from incident_rag import corpus, eval_results, telemetry
from incident_rag.pipeline import (
    AccessDeniedError,
    DEFAULT_RETRIEVAL_MODE,
    RETRIEVAL_MODES,
    AnswerResult,
    answer_question,
    format_metrics,
    retrieval_mode,
)


@dataclass(frozen=True)
class _QuestionOutcome:
    question: str
    result: AnswerResult | None
    error: str | None
    trace_id: str | None
    recording_unavailable: bool


def _recording_unavailable() -> bool:
    try:
        unavailable = telemetry.recording_status() == "unavailable"
    except telemetry.TelemetryConfigurationError:
        return False
    if unavailable:
        st.session_state["telemetry_unavailable"] = True
    return unavailable or st.session_state.get("telemetry_unavailable", False)


def _submit_question(question: str, mode: str, user: str | None) -> _QuestionOutcome:
    result: AnswerResult | None = None
    message: str | None = None
    try:
        with telemetry.operation(
            "ui.question",
            {"retrieval_mode": mode, "user_present": bool(user)},
        ) as span:
            try:
                answer_result = answer_question(question, mode=mode, user=user)
            except (ValueError, RuntimeError, OpenAIError) as error:
                span.set_outcome(
                    "denied" if isinstance(error, AccessDeniedError) else "error"
                )
                span.set_error(error)
                message = str(error)
            else:
                span.set_outcome("abstained" if answer_result.abstained else "success")
                result = answer_result
    except telemetry.TelemetryConfigurationError:
        return _QuestionOutcome(
            question,
            None,
            "Telemetry configuration is invalid.",
            None,
            False,
        )
    status_unavailable = telemetry.recording_status() == "unavailable"
    return _QuestionOutcome(
        question,
        result,
        message,
        span.visible_trace_id,
        status_unavailable,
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


def _trace_eval_results_load(
    outcome: str, reason: str | None, error: Exception | None
) -> None:
    """Trace a results-loading outcome once per session, not on every rerun."""
    if st.session_state.get("eval_results_traced") == outcome:
        return
    st.session_state["eval_results_traced"] = outcome
    with telemetry.operation("ui.eval_results_load") as span:
        if reason is not None:
            telemetry.event("operation.diagnostic", attributes={"reason": reason})
        if error is not None:
            span.set_outcome("error")
            span.set_error(error)


def render_eval_results() -> None:
    results = None
    missing = False
    unreadable_error: eval_results.ResultsUnreadableError | None = None
    try:
        results = eval_results.load_results()
    except eval_results.ResultsMissingError:
        missing = True
    except eval_results.ResultsUnreadableError as error:
        unreadable_error = error
    try:
        if missing:
            _trace_eval_results_load("missing", "results_missing", None)
        elif unreadable_error is not None:
            _trace_eval_results_load("unreadable", "results_unreadable", unreadable_error)
        else:
            _trace_eval_results_load("loaded", None, None)
    except telemetry.TelemetryConfigurationError:
        st.error("Telemetry configuration is invalid.")
        return
    if _recording_unavailable():
        st.warning(
            "Local telemetry recording is unavailable; new question traces may be incomplete."
        )
    if results is None:
        if missing:
            st.info("No eval results yet. Run `make eval` to produce them.")
        else:
            st.error(
                f"The eval results file could not be used: {unreadable_error}. "
                "Re-run `make eval`."
            )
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
        users = corpus.load_manifest_users()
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
    history: list[_QuestionOutcome] = st.session_state.setdefault("history", [])
    if _recording_unavailable():
        st.warning(
            "Local telemetry recording is unavailable; new question traces may be incomplete."
        )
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
        with st.spinner("Searching postmortems..."):
            outcome = _submit_question(question, mode, user)
            history.append(outcome)
            if outcome.recording_unavailable:
                st.session_state["telemetry_unavailable"] = True

    for outcome in history:
        with st.chat_message("user"):
            st.write(outcome.question)
        with st.chat_message("assistant"):
            if outcome.trace_id:
                st.caption(f"Trace ID: {outcome.trace_id}")
                if outcome.recording_unavailable:
                    st.warning("Recording stopped; this trace may be incomplete.")
            elif outcome.recording_unavailable:
                st.warning("Recording was unavailable; this question has no trace ID.")
            if outcome.error is not None:
                st.error(outcome.error)
            elif outcome.result is not None:
                render_result(outcome.result)
