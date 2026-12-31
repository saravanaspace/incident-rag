import asyncio
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import threading
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.types import TextContent
from openai import OpenAI, OpenAIError
from pytest import MonkeyPatch

import incident_rag.pipeline as pipeline
import incident_rag.mcp_server as mcp_server
from incident_rag.mcp_server import create_server


THREE_TOOLS = {"list_postmortems", "search_postmortems", "ask_postmortems"}


def _telemetry_records() -> list[dict[str, Any]]:
    log_dir = Path(os.environ["INCIDENT_RAG_LOG_DIR"])
    return [
        json.loads(line)
        for path in log_dir.glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def _entry(
    title: str, company: str, source_url: str, allowed_users: list[str]
) -> dict[str, Any]:
    return {
        "title": title,
        "company": company,
        "source_url": source_url,
        "format": "markdown",
        "language": "en",
        "retrieved_at": "2026-01-01T00:00:00+00:00",
        "content_sha256": "a" * 64,
        "allowed_users": allowed_users,
    }


@pytest.fixture
def listing_manifest(tmp_path: Path, monkeypatch: MonkeyPatch) -> Path:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "candidates": [
                    _entry(
                        "Database recovery",
                        "Zeta",
                        "https://example.test/zeta",
                        ["alice"],
                    ),
                    _entry(
                        "Queue outage",
                        "Acme",
                        "https://example.test/acme",
                        ["alice", "bob"],
                    ),
                    _entry(
                        "API failure",
                        "Acme",
                        "https://example.test/api",
                        ["alice", "bob"],
                    ),
                    _entry(
                        "Restricted incident",
                        "Hidden",
                        "https://example.test/hidden",
                        ["bob"],
                    ),
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest)
    return manifest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_list_postmortems_returns_only_permitted_metadata(
    listing_manifest: Path,
) -> None:
    server = create_server(user="alice")

    async with Client(server, raise_exceptions=True) as client:
        tools = await client.list_tools()
        result = await client.call_tool("list_postmortems", {})
        instructions = client.instructions

    assert {tool.name for tool in tools.tools} == THREE_TOOLS
    tool = next(tool for tool in tools.tools if tool.name == "list_postmortems")
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.open_world_hint is False
    assert tool.input_schema["properties"]["limit"]["minimum"] == 1
    assert tool.input_schema["properties"]["limit"]["maximum"] == 100
    assert tool.input_schema["properties"]["limit"]["default"] == 25
    assert tool.input_schema["properties"]["offset"]["minimum"] == 0
    assert tool.input_schema["properties"]["offset"]["default"] == 0
    assert "user" not in tool.input_schema["properties"]
    assert tool.output_schema is not None
    assert set(tool.output_schema["properties"]) == {"postmortems", "total", "returned"}
    assert "allowed_users" not in json.dumps(tool.output_schema)
    assert instructions is not None
    assert "simulated User" in instructions
    assert "authentication" in instructions
    assert tool.description is not None
    assert "Free" in tool.description
    assert "no API key" in tool.description
    assert "model provider" in tool.description
    assert result.is_error is False
    expected = {
        "postmortems": [
            {
                "title": "API failure",
                "company": "Acme",
                "source_url": "https://example.test/api",
            },
            {
                "title": "Queue outage",
                "company": "Acme",
                "source_url": "https://example.test/acme",
            },
            {
                "title": "Database recovery",
                "company": "Zeta",
                "source_url": "https://example.test/zeta",
            },
        ],
        "total": 3,
        "returned": 3,
    }
    assert result.structured_content == expected
    assert isinstance(result.content[0], TextContent)
    assert json.loads(result.content[0].text) == expected


@pytest.mark.anyio
async def test_list_postmortems_filters_and_pages_the_permitted_total(
    listing_manifest: Path,
) -> None:
    async with Client(create_server(user="alice")) as client:
        page = await client.call_tool(
            "list_postmortems", {"filter": "ACME", "limit": 1, "offset": 1}
        )
        beyond_end = await client.call_tool(
            "list_postmortems", {"filter": "outage", "limit": 1, "offset": 1}
        )

    assert page.structured_content == {
        "postmortems": [
            {
                "title": "Queue outage",
                "company": "Acme",
                "source_url": "https://example.test/acme",
            }
        ],
        "total": 2,
        "returned": 1,
    }
    assert beyond_end.structured_content == {
        "postmortems": [],
        "total": 1,
        "returned": 0,
    }


@pytest.mark.parametrize("user", ["alice", "bob", None])
def test_listing_and_retrieval_share_one_permission_rule(
    listing_manifest: Path, user: str | None
) -> None:
    page = pipeline.list_permitted_postmortems(user, limit=100)
    listed = {entry.source_url for entry in page.postmortems}

    assert listed == pipeline.permitted_source_urls(user)


def test_unreadable_manifest_skips_the_user_check_with_a_visible_note(
    monkeypatch: MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unreadable() -> tuple[str, ...]:
        raise OSError("/SENTINEL/path")

    monkeypatch.setattr(mcp_server, "load_manifest_users", unreadable)

    mcp_server._warn_unknown_user("alice")

    stderr = capsys.readouterr().err
    assert "could not check the user against the manifest" in stderr
    assert "SENTINEL" not in stderr


@pytest.mark.anyio
async def test_list_postmortems_reads_permission_changes_on_the_next_call(
    listing_manifest: Path,
) -> None:
    async with Client(create_server(user="alice")) as client:
        before = await client.call_tool("list_postmortems", {})
        data = json.loads(listing_manifest.read_text(encoding="utf-8"))
        data["candidates"][0]["allowed_users"] = ["bob"]
        listing_manifest.write_text(json.dumps(data), encoding="utf-8")
        after = await client.call_tool("list_postmortems", {})

    assert before.structured_content is not None
    assert before.structured_content["total"] == 3
    assert after.structured_content is not None
    assert after.structured_content["total"] == 2


@pytest.mark.anyio
async def test_list_postmortems_without_a_user_returns_nothing(
    listing_manifest: Path,
) -> None:
    async with Client(create_server(user=None)) as client:
        result = await client.call_tool("list_postmortems", {})

    assert result.is_error is False
    assert result.structured_content == {
        "postmortems": [],
        "total": 0,
        "returned": 0,
    }


@pytest.mark.anyio
@pytest.mark.parametrize("user", ["charlie", "Alice"])
async def test_list_postmortems_denies_a_user_with_no_permitted_entries(
    listing_manifest: Path, user: str
) -> None:
    async with Client(create_server(user=user)) as client:
        result = await client.call_tool("list_postmortems", {})

    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert "Access denied." in result.content[0].text
    assert "Restricted incident" not in result.content[0].text
    assert "example.test/hidden" not in result.content[0].text
    denied = [
        record
        for record in _telemetry_records()
        if record["event"] == "operation.finished"
        and record["operation"] == "mcp.list_postmortems"
    ]
    assert len(denied) == 1
    assert denied[0]["outcome"] == "denied"


@pytest.mark.anyio
async def test_list_postmortems_rejects_bad_paging_and_cannot_switch_users(
    listing_manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async with Client(create_server(user="alice")) as client:
        invalid_limit = await client.call_tool(
            "list_postmortems", {"limit": 101}
        )
        invalid_trace_outcomes = [
            record["outcome"]
            for record in _telemetry_records()
            if record["event"] == "operation.finished"
            and record["operation"] == "mcp.list_postmortems"
        ]
        attempted_override = await client.call_tool(
            "list_postmortems", {"user": "SENTINEL user"}
        )

    stderr = capsys.readouterr().err
    assert invalid_limit.is_error is True
    assert invalid_trace_outcomes == ["error"]
    assert isinstance(invalid_limit.content[0], TextContent)
    assert invalid_limit.content[0].text == "limit must be an integer from 1 to 100."
    assert attempted_override.is_error is True
    assert isinstance(attempted_override.content[0], TextContent)
    assert attempted_override.content[0].text == (
        "Only filter, limit, and offset are valid arguments."
    )
    assert "SENTINEL user" not in stderr


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"offset": -1}, "offset must be a non-negative integer."),
        ({"filter": 42}, "filter must be a string or null."),
        (
            {"limit": "SENTINEL private"},
            "limit must be an integer from 1 to 100.",
        ),
    ],
)
async def test_list_postmortems_returns_fixed_validation_errors(
    listing_manifest: Path,
    arguments: dict[str, Any],
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with Client(create_server(user="alice")) as client:
        result = await client.call_tool("list_postmortems", arguments)

    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].text == message
    assert "SENTINEL private" not in result.content[0].text
    stderr = capsys.readouterr().err
    assert message in stderr
    assert "SENTINEL private" not in stderr


@pytest.mark.anyio
async def test_list_postmortems_maps_manifest_failure_without_disclosing_path(
    listing_manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing_manifest.write_text("{", encoding="utf-8")

    async with Client(create_server(user="alice")) as client:
        result = await client.call_tool("list_postmortems", {})

    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert "Manifest is not ready" in result.content[0].text
    assert str(listing_manifest) not in result.content[0].text
    assert str(listing_manifest) not in capsys.readouterr().err


@pytest.mark.anyio
async def test_list_postmortems_maps_unexpected_failure_to_generic_tool_error(
    listing_manifest: Path, monkeypatch: MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    original = pipeline.list_permitted_postmortems

    def fail_list(*_args: Any, **_kwargs: Any) -> pipeline.PostmortemPage:
        raise RuntimeError("SENTINEL secret")

    monkeypatch.setattr(
        pipeline,
        "list_permitted_postmortems",
        fail_list,
    )

    async with Client(create_server(user="alice")) as client:
        result = await client.call_tool("list_postmortems", {})
        monkeypatch.setattr(pipeline, "list_permitted_postmortems", original)
        recovered = await client.call_tool("list_postmortems", {})

    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert "unexpected internal error" in result.content[0].text.lower()
    assert "SENTINEL" not in result.content[0].text
    stderr = capsys.readouterr().err
    assert "RuntimeError" in stderr
    assert "SENTINEL" not in stderr
    log_dir = Path(os.environ["INCIDENT_RAG_LOG_DIR"])
    records = "".join(path.read_text(encoding="utf-8") for path in log_dir.glob("*.jsonl"))
    assert "SENTINEL" not in records
    assert "secret" not in records
    assert recovered.is_error is False
    assert recovered.structured_content is not None
    assert recovered.structured_content["total"] == 3


@pytest.mark.anyio
async def test_list_postmortems_uses_independent_payload_free_traces(
    listing_manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async with Client(create_server(user="alice")) as client:
        results = await asyncio.gather(
            client.call_tool(
                "list_postmortems", {"filter": "TRACE_SENTINEL_ALPHA"}
            ),
            client.call_tool(
                "list_postmortems", {"filter": "TRACE_SENTINEL_BETA"}
            ),
        )

    roots = [
        record
        for record in _telemetry_records()
        if record["event"] == "operation.started"
        and record["operation"] == "mcp.list_postmortems"
    ]
    records = _telemetry_records()
    children = [
        record
        for record in _telemetry_records()
        if record["event"] == "operation.started"
        and record["operation"] == "pipeline.list_postmortems"
    ]
    assert len(roots) == 2
    assert len({record["trace_id"] for record in roots}) == 2
    assert all(record["attributes"]["user_present"] is True for record in roots)
    assert len(children) == 2
    assert all(
        any(
            root["trace_id"] == child["trace_id"]
            and root["span_id"] == child["parent_span_id"]
            for root in roots
        )
        for child in children
    )
    assert all(
        record["outcome"] == "success"
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "mcp.list_postmortems"
    )
    assert all(
        result.structured_content == {
            "postmortems": [],
            "total": 0,
            "returned": 0,
        }
        for result in results
    )
    serialized_records = json.dumps(records)
    stderr = capsys.readouterr().err
    assert "TRACE_SENTINEL" not in serialized_records
    assert "TRACE_SENTINEL" not in stderr
    assert all(
        f"Trace ID: {record['trace_id']}" in stderr for record in roots
    )
    serialized_results = json.dumps(
        [result.structured_content for result in results]
    )
    assert all(record["trace_id"] not in serialized_results for record in roots)


@pytest.mark.anyio
async def test_mcp_server_supports_an_earlier_protocol_revision(
    listing_manifest: Path,
) -> None:
    async with Client(create_server(user="alice"), mode="legacy") as client:
        tools = await client.list_tools()
        result = await client.call_tool("list_postmortems", {})
        protocol_version = client.protocol_version

    assert protocol_version == "2025-11-25"
    assert {tool.name for tool in tools.tools} == THREE_TOOLS
    assert result.is_error is False


def _stdio_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("OPENAI_API_KEY", None)
    environment["INCIDENT_RAG_TELEMETRY_ENABLED"] = "false"
    environment.pop("INCIDENT_RAG_LOG_LEVEL", None)
    environment.pop("INCIDENT_RAG_LOG_DIR", None)
    environment["RETRIEVAL_MODE"] = "hybrid"
    return environment


@pytest.mark.anyio
async def test_stdio_subprocess_initializes_lists_and_calls_without_an_index(
    capfd: pytest.CaptureFixture[str],
) -> None:
    cases = [
        ("alice", None, True),
        (None, "bob", True),
        ("", "alice", False),
        (None, None, False),
    ]
    for user_argument, environment_user, expected_visible in cases:
        environment = _stdio_environment()
        args = ["-m", "incident_rag.mcp_server"]
        environment.pop("INCIDENT_RAG_USER", None)
        if environment_user is not None:
            environment["INCIDENT_RAG_USER"] = environment_user
        if user_argument is not None:
            args.extend(["--user", user_argument])
        parameters = StdioServerParameters(
            command=sys.executable,
            args=args,
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
        )

        async with Client(parameters) as client:
            tools = await client.list_tools()
            result = await client.call_tool("list_postmortems", {})

        assert {tool.name for tool in tools.tools} == THREE_TOOLS
        assert result.is_error is False
        assert result.structured_content is not None
        if not expected_visible:
            assert result.structured_content == {
                "postmortems": [],
                "total": 0,
                "returned": 0,
            }
        else:
            assert result.structured_content["total"] > 0
    diagnostics = capfd.readouterr()
    assert "Trace ID:" not in diagnostics.err


def test_stdio_subprocess_warns_once_for_unknown_user() -> None:
    environment = _stdio_environment()
    result = subprocess.run(
        [sys.executable, "-m", "incident_rag.mcp_server", "--user", "unknown-user"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        input="",
        capture_output=True,
        text=True,
        timeout=30,
    )

    warning = "warning: user 'unknown-user' is not in the manifest"
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr.count(warning) == 1


@pytest.mark.parametrize(
    ("name", "value", "expected_error"),
    [
        ("INCIDENT_RAG_LOG_LEVEL", "NOPE", "Telemetry configuration is invalid."),
        ("RETRIEVAL_MODE", "nope", "RETRIEVAL_MODE must be one of"),
    ],
)
def test_stdio_subprocess_rejects_bad_startup_configuration(
    name: str, value: str, expected_error: str
) -> None:
    environment = _stdio_environment()
    environment[name] = value
    if name == "INCIDENT_RAG_LOG_LEVEL":
        environment["INCIDENT_RAG_TELEMETRY_ENABLED"] = "true"
    result = subprocess.run(
        [sys.executable, "-m", "incident_rag.mcp_server"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        input="",
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 1
    assert result.stdout == ""
    assert expected_error in result.stderr


# --- search_postmortems and ask_postmortems ---------------------------------

RESTRICTED_URL = "https://restricted.example/SENTINEL-url"
RESTRICTED_TITLE = "SENTINEL restricted title"
RESTRICTED_TEXT = "ZX9 timeout classified recovery secret"
PUBLIC_URLS = [f"https://public.example/{i}" for i in range(6)]
QUESTION = "public recovery procedure"


class _Retrieval:
    def __init__(self, manifest: Path, client: Mock, embed_calls: list[list[str]]) -> None:
        self.manifest = manifest
        self.client = client
        self.embed_calls = embed_calls

    def set_users(self, users_by_url: dict[str, list[str]]) -> None:
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        for entry in data["candidates"]:
            entry["allowed_users"] = users_by_url.get(entry["source_url"], [])
        self.manifest.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def retrieval(tmp_path: Path, monkeypatch: MonkeyPatch) -> _Retrieval:
    manifest = tmp_path / "manifest.json"
    entries = [_entry(RESTRICTED_TITLE, "Hidden", RESTRICTED_URL, ["alice"])]
    entries.extend(
        _entry(f"Public {i}", "Zorbex" if i == 5 else "Example", url, ["alice", "bob"])
        for i, url in enumerate(PUBLIC_URLS)
    )
    manifest.write_text(json.dumps({"candidates": entries}), encoding="utf-8")
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    embed_calls: list[list[str]] = []

    def embed(texts: Any) -> list[list[float]]:
        embed_calls.append(list(texts))
        return [
            [0.0, 1.0] if "public" in text.lower() else [1.0, 0.0] for text in texts
        ]

    monkeypatch.setattr(pipeline, "embed", embed)
    collection = pipeline.open_collection(create=True)
    rows = [
        (f"secret-{i}", RESTRICTED_URL, RESTRICTED_TITLE, "Hidden", RESTRICTED_TEXT, [1.0, 0.0])
        for i in range(pipeline.CANDIDATE_POOL + 1)
    ]
    for i, url in enumerate(PUBLIC_URLS):
        company = "Zorbex" if i == 5 else "Example"
        rows.append(
            (f"public-{i}", url, f"Public {i}", company,
             f"ZX9 public recovery procedure {i}", [0.8, 0.2 + i / 10])
        )
    for id_, url, title, company, text, vector in rows:
        collection.add(
            ids=[id_],
            documents=[text],
            embeddings=cast(Any, [vector]),
            metadatas=[{"title": title, "company": company, "source_url": url}],
        )

    def generate(**kwargs: Any) -> SimpleNamespace:
        content = kwargs["messages"][1]["content"]
        if "ABSTAIN" in content:
            reply = "INSUFFICIENT_EVIDENCE"
        else:
            reply = f"{content.split('Retrieved evidence:' + chr(10))[1].splitlines()[1]} [1]."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    client = Mock()
    client.chat.completions.create.side_effect = generate
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("RETRIEVAL_MODE", raising=False)
    return _Retrieval(manifest, client, embed_calls)


def _text(result: Any) -> str:
    assert isinstance(result.content[0], TextContent)
    return str(result.content[0].text)


def _root_outcomes(operation: str) -> list[str]:
    return [
        record["outcome"]
        for record in _telemetry_records()
        if record["event"] == "operation.finished" and record["operation"] == operation
    ]


def _stderr_and_records(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().err + json.dumps(_telemetry_records())


@pytest.mark.anyio
async def test_tool_list_publishes_three_read_only_tools_with_bounded_schemas(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="alice")) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    assert set(tools) == THREE_TOOLS
    for tool in tools.values():
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.output_schema is not None
        assert "user" not in tool.input_schema["properties"]
    assert tools["search_postmortems"].annotations.open_world_hint is False  # type: ignore[union-attr]
    assert tools["ask_postmortems"].annotations.open_world_hint is True  # type: ignore[union-attr]
    assert tools["list_postmortems"].annotations.open_world_hint is False  # type: ignore[union-attr]
    for name, field in (("search_postmortems", "query"), ("ask_postmortems", "question")):
        properties = tools[name].input_schema["properties"]
        assert properties[field]["maxLength"] == 2000
        assert properties[field]["minLength"] == 1
        assert tools[name].input_schema["required"] == [field]
        assert "vector" in json.dumps(properties["retrieval_mode"])
        assert "hybrid" in json.dumps(properties["retrieval_mode"])
    search = tools["search_postmortems"].description or ""
    assert "no generation-provider call" in search
    assert "third-party" in search and "model provider" in search
    ask = tools["ask_postmortems"].description or ""
    assert "generation provider" in ask and "Answer cache" in ask


@pytest.mark.anyio
@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
async def test_search_returns_ranked_cited_excerpts_without_a_provider(
    retrieval: _Retrieval, mode: str
) -> None:
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(
            "search_postmortems", {"query": QUESTION, "retrieval_mode": mode}
        )

    assert result.is_error is False
    assert result.structured_content is not None
    assert json.loads(_text(result)) == result.structured_content
    chunks = result.structured_content["chunks"]
    assert result.structured_content["retrieval_mode"] == mode
    assert 0 < len(chunks) <= pipeline.TOP_K
    expected = pipeline.retrieve(QUESTION, mode, user="bob")
    assert [chunk["text"] for chunk in chunks] == [chunk.text for chunk in expected]
    assert [chunk["score"] for chunk in chunks] == [chunk.score for chunk in expected]
    for chunk in chunks:
        assert len(chunk["text"]) <= pipeline.CHUNK_SIZE
        assert set(chunk["citation"]) == {"number", "title", "company", "source_url"}
        assert chunk["citation"]["source_url"] in PUBLIC_URLS
    assert chunks[0]["citation"]["number"] == 1
    retrieval.client.chat.completions.create.assert_not_called()


@pytest.mark.anyio
async def test_search_resolves_the_mode_from_argument_then_environment_then_hybrid(
    retrieval: _Retrieval, monkeypatch: MonkeyPatch
) -> None:
    async with Client(create_server(user="bob")) as client:
        default = await client.call_tool("search_postmortems", {"query": QUESTION})
        monkeypatch.setenv("RETRIEVAL_MODE", "vector")
        from_environment = await client.call_tool("search_postmortems", {"query": QUESTION})
        explicit = await client.call_tool(
            "search_postmortems", {"query": QUESTION, "retrieval_mode": "hybrid"}
        )

    modes = [
        result.structured_content["retrieval_mode"]
        for result in (default, from_environment, explicit)
    ]
    assert modes == ["hybrid", "vector", "hybrid"]


@pytest.mark.anyio
async def test_hybrid_search_finds_a_company_that_only_metadata_mentions(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(
            "search_postmortems", {"query": "public Zorbex", "retrieval_mode": "hybrid"}
        )

    assert result.structured_content is not None
    assert result.structured_content["chunks"][0]["citation"]["company"] == "Zorbex"


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["search_postmortems", "ask_postmortems"])
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"text": ""}, "must be a non-blank string of at most 2000 characters."),
        ({"text": "   \n"}, "must be a non-blank string of at most 2000 characters."),
        ({"text": "a" * 2001}, "must be a non-blank string of at most 2000 characters."),
        (
            {"text": "ok", "retrieval_mode": "SENTINEL fuzzy"},
            "retrieval_mode must be one of: vector, hybrid.",
        ),
        ({"text": "ok", "user": "alice"}, "are valid arguments."),
    ],
)
async def test_text_tools_reject_invalid_input_with_fixed_messages(
    retrieval: _Retrieval,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    arguments: dict[str, Any],
    message: str,
) -> None:
    field = "query" if tool == "search_postmortems" else "question"
    sent = {(field if key == "text" else key): value for key, value in arguments.items()}
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(tool, sent)

    assert result.is_error is True
    assert message in _text(result)
    assert "SENTINEL" not in _text(result) + capsys.readouterr().err
    assert retrieval.embed_calls == []
    retrieval.client.chat.completions.create.assert_not_called()
    assert _root_outcomes(f"mcp.{tool}") == ["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["search_postmortems", "ask_postmortems"])
async def test_text_tools_accept_the_maximum_length(
    retrieval: _Retrieval, tool: str
) -> None:
    field = "query" if tool == "search_postmortems" else "question"
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(tool, {field: "public " * 285 + "x" * 5})

    assert result.is_error is False


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["search_postmortems", "ask_postmortems"])
@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
async def test_restricted_best_match_gives_only_generic_denial(
    retrieval: _Retrieval, capsys: pytest.CaptureFixture[str], tool: str, mode: str
) -> None:
    field = "query" if tool == "search_postmortems" else "question"
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(tool, {field: "ZX9 timeout", "retrieval_mode": mode})

    assert result.is_error is True
    assert "Access denied." in _text(result)
    leaked = _text(result) + _stderr_and_records(capsys)
    for sentinel in (RESTRICTED_TEXT, RESTRICTED_TITLE, RESTRICTED_URL, "ZX9 timeout"):
        assert sentinel not in leaked
    retrieval.client.chat.completions.create.assert_not_called()
    outcomes = [
        record["outcome"]
        for record in _telemetry_records()
        if record["event"] == "operation.finished" and record["operation"] == f"mcp.{tool}"
    ]
    assert outcomes == ["denied"]


@pytest.mark.anyio
async def test_alice_can_search_and_ask_about_the_restricted_document(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="alice")) as client:
        found = await client.call_tool("search_postmortems", {"query": "ZX9 timeout"})
        answer = await client.call_tool("ask_postmortems", {"question": "ZX9 timeout"})

    assert found.structured_content is not None
    assert found.structured_content["chunks"][0]["citation"]["source_url"] == RESTRICTED_URL
    assert answer.structured_content is not None
    assert answer.structured_content["citations"][0]["source_url"] == RESTRICTED_URL


@pytest.mark.anyio
async def test_no_user_gets_empty_search_and_an_abstention_without_embedding_or_generation(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user=None)) as client:
        found = await client.call_tool("search_postmortems", {"query": QUESTION})
        answer = await client.call_tool("ask_postmortems", {"question": QUESTION})

    assert found.is_error is False
    assert found.structured_content == {"retrieval_mode": "hybrid", "chunks": []}
    assert answer.structured_content is not None
    assert answer.structured_content["abstained"] is True
    assert answer.structured_content["citations"] == []
    assert answer.structured_content["cost_usd"] == 0.0
    assert retrieval.embed_calls == []
    retrieval.client.chat.completions.create.assert_not_called()


@pytest.mark.anyio
async def test_permission_changes_apply_to_the_next_call_before_cache_reuse(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="bob")) as client:
        first = await client.call_tool("ask_postmortems", {"question": QUESTION})
        repeat = await client.call_tool("ask_postmortems", {"question": QUESTION})
        retrieval.set_users({RESTRICTED_URL: ["alice"]})
        revoked = await client.call_tool("ask_postmortems", {"question": QUESTION})
        search = await client.call_tool("search_postmortems", {"query": QUESTION})

    assert first.structured_content["cached"] is False
    assert repeat.structured_content["cached"] is True
    assert revoked.is_error is True and "Access denied." in _text(revoked)
    assert search.is_error is True and "Access denied." in _text(search)
    assert retrieval.client.chat.completions.create.call_count == 1


@pytest.mark.anyio
async def test_ask_returns_a_grounded_answer_with_citations_and_metrics(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool("ask_postmortems", {"question": QUESTION})

    assert result.is_error is False
    data = result.structured_content
    assert data is not None
    assert json.loads(_text(result)) == data
    assert set(data) == {
        "answer", "abstained", "citations", "cached", "retrieval_mode",
        "latency_seconds", "retrieval_seconds", "generation_seconds",
        "cost_usd", "total_tokens",
    }
    assert data["abstained"] is False and data["cached"] is False
    assert data["retrieval_mode"] == "hybrid"
    assert data["total_tokens"] == 15
    assert data["citations"][0]["number"] == 1
    assert data["citations"][0]["source_url"] in PUBLIC_URLS
    assert "public recovery procedure" in data["answer"]
    assert "chunks" not in data and "text" not in json.dumps(data["citations"])


@pytest.mark.anyio
async def test_ask_reports_abstention_and_null_cost_when_usage_is_unknown(
    retrieval: _Retrieval,
) -> None:
    retrieval.client.chat.completions.create.side_effect = lambda **_: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="INSUFFICIENT_EVIDENCE"))],
        usage=None,
    )
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool("ask_postmortems", {"question": QUESTION})

    assert result.structured_content is not None
    assert result.structured_content["abstained"] is True
    assert result.structured_content["citations"] == []
    assert result.structured_content["answer"] == pipeline.ABSTENTION_MESSAGE
    assert result.structured_content["cost_usd"] is None
    outcomes = [
        record["outcome"]
        for record in _telemetry_records()
        if record["event"] == "operation.finished" and record["operation"] == "mcp.ask_postmortems"
    ]
    assert outcomes == ["abstained"]


@pytest.mark.anyio
@pytest.mark.parametrize(("cache", "calls"), [("on", 1), ("off", 2)])
async def test_ask_uses_the_answer_cache_only_when_enabled(
    retrieval: _Retrieval, monkeypatch: MonkeyPatch, cache: str, calls: int
) -> None:
    monkeypatch.setenv("ANSWER_CACHE", cache)
    async with Client(create_server(user="bob")) as client:
        first = await client.call_tool("ask_postmortems", {"question": QUESTION})
        repeat = await client.call_tool("ask_postmortems", {"question": QUESTION})

    assert first.structured_content["cached"] is False
    assert repeat.structured_content["cached"] is (cache == "on")
    if cache == "on":
        assert repeat.structured_content["cost_usd"] == 0.0
        assert repeat.structured_content["total_tokens"] == 0
    assert retrieval.client.chat.completions.create.call_count == calls


@pytest.mark.anyio
async def test_each_ask_sends_the_provider_only_its_own_question(
    retrieval: _Retrieval,
) -> None:
    async with Client(create_server(user="bob")) as client:
        await client.call_tool("ask_postmortems", {"question": "FIRST public recovery"})
        await client.call_tool("search_postmortems", {"query": "SEARCH public recovery"})
        await client.call_tool("ask_postmortems", {"question": "SECOND public recovery"})

    requests = [
        json.dumps(call.kwargs["messages"])
        for call in retrieval.client.chat.completions.create.call_args_list
    ]
    assert len(requests) == 2
    assert "FIRST" in requests[0] and "SECOND" not in requests[0]
    assert "SECOND" in requests[1]
    assert "FIRST" not in requests[1] and "SEARCH" not in requests[1]


@pytest.mark.anyio
async def test_missing_key_and_provider_failures_are_a_fixed_generation_error(
    retrieval: _Retrieval, monkeypatch: MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async with Client(create_server(user="bob")) as client:
        retrieval.client.chat.completions.create.side_effect = OpenAIError(
            "SENTINEL sk-secret-key provider text"
        )
        failed = await client.call_tool("ask_postmortems", {"question": QUESTION})
        retrieval.client.chat.completions.create.side_effect = None
        monkeypatch.setattr(pipeline, "OpenAI", OpenAI)  # the real client, no key
        no_key = await client.call_tool("ask_postmortems", {"question": "no key public"})
        monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=retrieval.client))
        retrieval.client.chat.completions.create.side_effect = lambda **_: SimpleNamespace(
            choices=[], usage=None
        )
        empty = await client.call_tool("ask_postmortems", {"question": "empty reply public"})
        search = await client.call_tool("search_postmortems", {"query": QUESTION})

    for result in (failed, no_key, empty):
        assert result.is_error is True
        assert "Answer generation is unavailable" in _text(result)
        assert "search_postmortems still works" in _text(result)
        assert "SENTINEL" not in _text(result) and "sk-" not in _text(result)
    leaked = _stderr_and_records(capsys)
    assert "OpenAIError" in leaked
    assert "SENTINEL" not in leaked and "sk-secret" not in leaked
    assert search.is_error is False
    assert _root_outcomes("mcp.ask_postmortems") == ["error", "error", "error"]


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["search_postmortems", "ask_postmortems"])
async def test_unready_index_is_a_fixed_error_without_local_paths(
    retrieval: _Retrieval,
    monkeypatch: MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool: str,
) -> None:
    missing = tmp_path / "SENTINEL-missing-index"
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", missing)
    field = "query" if tool == "search_postmortems" else "question"
    async with Client(create_server(user="bob")) as client:
        result = await client.call_tool(tool, {field: QUESTION})

    assert result.is_error is True
    assert "Index is not ready" in _text(result)
    assert "SENTINEL" not in _text(result) + _stderr_and_records(capsys)
    assert str(tmp_path) not in _text(result)
    assert _root_outcomes(f"mcp.{tool}") == ["error"]


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["search_postmortems", "ask_postmortems"])
async def test_unexpected_failure_is_generic_logs_only_the_type_and_recovers(
    retrieval: _Retrieval,
    monkeypatch: MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
) -> None:
    field = "query" if tool == "search_postmortems" else "question"
    original = pipeline.embed

    def broken(_texts: Any) -> list[list[float]]:
        raise RuntimeError("SENTINEL secret /home/private")

    async with Client(create_server(user="bob")) as client:
        monkeypatch.setattr(pipeline, "embed", broken)
        failed = await client.call_tool(tool, {field: QUESTION})
        monkeypatch.setattr(pipeline, "embed", original)
        recovered = await client.call_tool(tool, {field: QUESTION})

    assert failed.is_error is True
    assert "unexpected internal error" in _text(failed).lower()
    leaked = _stderr_and_records(capsys)
    assert "RuntimeError" in leaked
    assert "SENTINEL" not in _text(failed) + leaked
    assert recovered.is_error is False
    assert _root_outcomes(f"mcp.{tool}") == ["error", "success"]


@pytest.mark.anyio
async def test_search_and_ask_calls_have_independent_payload_free_traces(
    retrieval: _Retrieval, capsys: pytest.CaptureFixture[str]
) -> None:
    async with Client(create_server(user="bob")) as client:
        results = await asyncio.gather(
            client.call_tool("search_postmortems", {"query": "TRACE_SENTINEL public"}),
            client.call_tool(
                "ask_postmortems",
                {"question": "TRACE_SENTINEL public", "retrieval_mode": "vector"},
            ),
            client.call_tool("ask_postmortems", {"question": "TRACE_SENTINEL_B public"}),
        )

    records = _telemetry_records()
    roots = [
        record
        for record in records
        if record["event"] == "operation.started" and record["operation"].startswith("mcp.")
    ]
    assert sorted(record["operation"] for record in roots) == [
        "mcp.ask_postmortems", "mcp.ask_postmortems", "mcp.search_postmortems",
    ]
    assert len({record["trace_id"] for record in roots}) == 3
    assert all(record["attributes"]["user_present"] is True for record in roots)
    finished = {
        record["trace_id"]: record["attributes"].get("retrieval_mode")
        for record in records
        if record["event"] == "operation.finished" and record["operation"].startswith("mcp.")
    }
    assert sorted(finished.values()) == ["hybrid", "hybrid", "vector"]
    for root in roots:
        beneath = [
            record["operation"]
            for record in records
            if record["event"] == "operation.started"
            and record["trace_id"] == root["trace_id"]
            and record["parent_span_id"] is not None
        ]
        assert "pipeline.retrieval" in beneath
    assert all(
        record["outcome"] == "success"
        for record in records
        if record["event"] == "operation.finished" and record["operation"].startswith("mcp.")
    )
    stderr = capsys.readouterr().err
    assert "TRACE_SENTINEL" not in json.dumps(records) + stderr
    assert all(f"Trace ID: {root['trace_id']}" in stderr for root in roots)
    serialized = json.dumps([result.structured_content for result in results])
    assert all(root["trace_id"] not in serialized for root in roots)


@pytest.mark.anyio
async def test_a_blocked_answer_does_not_block_protocol_traffic(
    retrieval: _Retrieval,
) -> None:
    started = threading.Event()
    release = threading.Event()
    original = retrieval.client.chat.completions.create.side_effect

    def blocked(**kwargs: Any) -> Any:
        started.set()
        assert release.wait(timeout=20)
        return original(**kwargs)

    retrieval.client.chat.completions.create.side_effect = blocked
    async with Client(create_server(user="bob")) as client:
        ask = asyncio.create_task(
            client.call_tool("ask_postmortems", {"question": QUESTION})
        )
        try:
            with anyio.fail_after(10):
                while not started.is_set():
                    await anyio.sleep(0.01)
                tools = await client.list_tools()
                listing = await client.call_tool("list_postmortems", {})
                search = await client.call_tool("search_postmortems", {"query": QUESTION})
            assert len(tools.tools) == 3
            assert listing.is_error is False and search.is_error is False
            assert not ask.done()
        finally:
            release.set()
        answer = await ask

    assert answer.is_error is False
    assert answer.structured_content["abstained"] is False


def test_stdout_stays_clean_when_library_code_prints_without_a_newline(
    tmp_path: Path,
) -> None:
    script = f"""
import json, sys
from pathlib import Path
import incident_rag.pipeline as p
from incident_rag.mcp_server import main
manifest = Path({str(tmp_path / "m.json")!r})
manifest.write_text(json.dumps({{"candidates": [{_entry("T", "C", "https://x.example/1", ["alice"])!r}]}}))
p.MANIFEST_PATH = manifest
p.VECTOR_STORE_DIR = Path({str(tmp_path / "chroma")!r})
def embed(texts):
    print("STDOUT_NOISE model download 100%", end="")
    return [[1.0, 0.0] for _ in texts]
p.embed = embed
c = p.open_collection(create=True)
c.add(ids=["a"], documents=["hello world"], embeddings=[[1.0, 0.0]],
      metadatas=[{{"title": "T", "company": "C", "source_url": "https://x.example/1"}}])
raise SystemExit(main(["--user", "alice"]))
"""
    environment = _stdio_environment()
    environment.pop("INCIDENT_RAG_USER", None)
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "search_postmortems",
                "arguments": {"query": "hello"},
            },
        },
    ]
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=1,
    )

    stdin = process.stdin
    stdout = process.stdout
    assert stdin is not None
    assert stdout is not None

    def receive_response() -> dict[str, Any]:
        with selectors.DefaultSelector() as selector:
            selector.register(stdout, selectors.EVENT_READ)
            assert selector.select(timeout=30)
        response = json.loads(stdout.readline())
        assert isinstance(response, dict)
        return response

    try:
        stdin.write(json.dumps(requests[0]) + "\n")
        stdin.flush()
        initialized = receive_response()
        stdin.write(json.dumps(requests[1]) + "\n")
        stdin.write(json.dumps(requests[2]) + "\n")
        stdin.flush()
        called = receive_response()
        stdin.close()
        process.stdin = None
        trailing_stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()

    assert process.returncode == 0
    assert initialized["id"] == 1
    assert called["id"] == 2
    assert called["result"]["isError"] is False
    assert trailing_stdout == ""
    assert "STDOUT_NOISE" in stderr
