# 0008: Treat an agent host as a data-egress recipient

**Status:** Accepted (2026-12-30)

## Context

[ADR 0002](0002-local-embeddings-and-groq-generation.md) records that retrieved
excerpts and questions are sent to the configured generation provider. The
stdio MCP server adds an Agent host as another recipient: tool results pass
through that host, whose model provider is selected by the operator.

The first MCP increment returns only permitted Postmortem title, company and
source URL metadata. Later search calls may return bounded excerpts to the same
host. An ask call continues to send its question and retrieved excerpts to the
generation provider and returns the grounded answer and Citations through the
host.

## Decision

- Treat the model provider selected in the Agent host as a recipient of any
  metadata or excerpts returned by MCP tools. The operator chooses that
  recipient by choosing and configuring the host.
- Keep the server local and stdio-only. The process opens no network listener,
  fixes one simulated User at startup and returns only data permitted to that
  User. This simulation is not authentication.
- Do not add a full-text or bulk-export tool. Either capability, or exposing the
  server over a network, requires a fresh licensing review under
  [ADR 0001](0001-drop-license-eligibility-for-local-prototype.md) and a
  separate ADR.

## Consequences

- Host configuration contains the launch command and simulated User only; API
  keys remain in the checkout's gitignored `.env`.
- Returned metadata and excerpts may leave the machine according to the host's
  own provider configuration, even though the MCP server itself makes no
  provider call for listing or search.
- The MCP layer remains bounded to permitted metadata and excerpts; it does not
  expose full Postmortem documents.
