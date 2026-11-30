import json
from types import SimpleNamespace
from typing import Any

import pytest
from incident_rag import judge
from incident_rag.pipeline import Citation, RetrievedChunk


def _response(content: str | None, prompt: int = 1000, completion: int = 200) -> Any:
    usage = SimpleNamespace(
        prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion
    )
    message = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


class _Client:
    def __init__(self, response: Any) -> None:
        self.requests: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._response = response

    def _create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        return self._response


CHUNKS = [RetrievedChunk("the cache failed", 0.9, Citation("T", "Co", "https://a.example/1", 1))]


def _judge(client: _Client, **overrides: Any) -> judge.JudgeResult:
    args: dict[str, Any] = {
        "question": "What failed?",
        "answer": "The cache [1].",
        "expected_sources": ["https://a.example/1"],
        "chunks": CHUNKS,
        "client": client,
    }
    return judge.judge_answer(**{**args, **overrides})


def test_valid_scores_are_parsed_with_tokens_and_separate_priced_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JUDGE_MODEL", raising=False)
    monkeypatch.setenv("JUDGE_INPUT_PRICE_PER_M", "1")
    monkeypatch.setenv("JUDGE_OUTPUT_PRICE_PER_M", "2")
    client = _Client(_response('```json\n{"correctness": 2, "faithfulness": 1}\n```'))

    result = _judge(client)

    assert (result.correctness, result.faithfulness, result.tokens) == (2, 1, 1200)
    assert result.cost_usd == pytest.approx((1000 * 1 + 200 * 2) / 1_000_000)
    request = client.requests[0]
    assert request["model"] == "openai/gpt-oss-20b"
    prompt = json.dumps(request["messages"])
    for expected in ("What failed?", "The cache [1].", "the cache failed", "https://a.example/1"):
        assert expected in prompt


def test_judge_model_and_prices_come_from_their_own_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JUDGE_MODEL", "other/judge")
    monkeypatch.delenv("JUDGE_INPUT_PRICE_PER_M", raising=False)
    client = _Client(_response('{"correctness": 0, "faithfulness": 0}'))

    result = _judge(client)

    assert client.requests[0]["model"] == "other/judge"
    assert result.cost_usd is None  # default prices only apply to the default judge model


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        None,
        "[1, 2]",
        '{"correctness": 2}',
        '{"correctness": 3, "faithfulness": 1}',
        '{"correctness": -1, "faithfulness": 1}',
        '{"correctness": "2", "faithfulness": 1}',
        '{"correctness": 1.5, "faithfulness": 1}',
        '{"correctness": true, "faithfulness": 1}',
    ],
)
def test_invalid_judge_responses_are_rejected_and_keep_the_reported_tokens(
    content: str | None,
) -> None:
    with pytest.raises(judge.JudgeError) as error:
        _judge(_Client(_response(content)))

    assert error.value.tokens == 1200
