# MCP server issue map

Source: [MCP server spec](./spec.md), from GitHub issue [#25](https://github.com/saravanaspace/incident-rag/issues/25).

The user approved this three-ticket breakdown and its blocking edges on 2026-12-30.
Issue 01 is implemented; its live Agent-host smoke remains unverified. Issues 02
and 03 are implemented with offline protocol tests on branch `feat/mcp-issues-02-03`; their live Agent-host smoke remains unverified.

## Tickets

| Ticket | Blocked by | Delivers | Implementation context |
| --- | --- | --- | --- |
| [01: Connect an agent host and list permitted Postmortems](./issues/01-connect-and-list-postmortems.md) | None | A documented stdio connection with fixed-User listing, configuration, safe errors, tracing, protocol tests and the data-egress ADR. | Implemented; live host smoke pending: [MCP server](../../src/incident_rag/mcp_server.py), [shared listing pipeline](../../src/incident_rag/pipeline.py), [protocol tests](../../tests/test_mcp_server.py), [Make tests](../../tests/test_project.py), [README](../../README.md), [data-egress ADR](../../docs/adr/0008-agent-host-data-egress.md). |
| [02: Search permitted Postmortem evidence](./issues/02-search-postmortem-evidence.md) | 01 | Bounded, cited search excerpts in both Retrieval modes without generation, with protocol tests and host evidence. | Implemented; live host smoke pending (GitHub [#37](https://github.com/saravanaspace/incident-rag/issues/37)): [MCP server](../../src/incident_rag/mcp_server.py), [shared retrieval](../../src/incident_rag/pipeline.py), [protocol tests](../../tests/test_mcp_server.py), [README](../../README.md), [verification guide](../../docs/agents/verification.md). |
| [03: Ask grounded questions with Citations and Answer-cache reuse](./issues/03-ask-grounded-questions.md) | 01 | Grounded answers or Abstention with Citations, metrics and cache reuse, responsive protocol traffic, protocol tests and host evidence. | Implemented; live host smoke pending (GitHub [#38](https://github.com/saravanaspace/incident-rag/issues/38)): [MCP server](../../src/incident_rag/mcp_server.py), [shared answer pipeline](../../src/incident_rag/pipeline.py), [Answer cache](../../src/incident_rag/answer_cache.py), [protocol tests](../../tests/test_mcp_server.py), [README](../../README.md), [verification guide](../../docs/agents/verification.md). |

## Working the frontier

- Ticket 01 can start immediately. Tickets 02 and 03 are blocked only by 01 and can then proceed independently; neither requires the other.
- No standalone prefactor is required. Add the public listing operation as part of the first demoable slice, reusing the existing permission rule.
- Intermediate deliveries advertise only implemented tools: list first, then search or ask, and finally exactly the three tools in the spec. Do not register placeholders.
- Each ticket owns tests, documentation and smoke evidence for its behavior. Whichever of 02 or 03 lands last also verifies the final tool contract and complete smoke matrix; this is a completion condition, not an extra blocking edge.
- Record live, mocked and unrun checks distinctly. Publication does not demonstrate MCP functionality or resolve a ticket.
- To resolve a ticket, verify its criteria, add an Answer, tick only verified boxes, set Status to resolved, and replace starting points above with actual implementation and test context. Update the spec's status to reflect delivered behavior.
- The GitHub parent is reference material only; publishing these local tickets does not modify or close it.
