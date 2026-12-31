import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest
from mcp import Client, StdioServerParameters
from mcp.types import TextContent
from pytest import MonkeyPatch

import incident_rag.pipeline as pipeline
import incident_rag.mcp_server as mcp_server
from incident_rag.mcp_server import create_server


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

    assert [tool.name for tool in tools.tools] == ["list_postmortems"]
    tool = tools.tools[0]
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
    assert [tool.name for tool in tools.tools] == ["list_postmortems"]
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

        assert [tool.name for tool in tools.tools] == ["list_postmortems"]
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
