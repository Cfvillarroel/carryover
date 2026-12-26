# Integrating a local orchestrator

Use one working directory per Git checkout and a stable CARRYOVER_V2_RUN label per
participant. The orchestrator chooses the next action, checks permissions, runs tools
and validates results. Carryover stores context and delivery receipts. It does not
intercept traffic or start another agent.

| Surface | Evidence in this alpha | Boundary |
| --- | --- | --- |
| Local CLI | Portable executable and Python entry point exercised with synthetic projects | Requires Git, Python and local storage |
| MCP stdio | Local JSON-RPC subprocess with a synthetic client | One read-only tool, no listener |
| Codex or Claude in a local environment | Candidate CLI or stdio integration | Client configuration and live sessions unverified |
| Grok or Devin in a remote environment | No connector shipped or tested | Only a reviewed handoff or separately authorized official integration after capability verification |
| Other cloud agents | No implicit local access | No tunnel, public endpoint, provider credentials or remote delivery |

These are integration boundaries. They make no claim about a vendor's current
features. A remote process cannot reach the local stdio process through its own
localhost. Keep any future bridge outside Core, restrict data by project and
recipient, obtain explicit approval before transmission and account for provider
costs. Do not share an unfiltered snapshot with a remote service.

## Contract for the alpha

- Invoke the executable with an argument array in a trusted directory. Treat nonzero exit as failure.
  Handle stdout as data and keep stderr separate. Use stdin with `save KIND -` to avoid shell quoting.
- `identity` returns opaque repo and recipient strings. An entry ID is meaningful in its project.
  `save` returns one ID. The four kinds are decision, pending, note and skill. A skill is a
  reusable procedure stored as inert text. It is never installed, dispatched or granted permissions.
- `recall --json TERMS` returns version 2 with an items array. Items have id, kind, text,
  truncated and evidence_preview. Text is a preview of up to 144 characters. Read show for
  details. The entire JSON payload stays within 2,048 characters and can contain fewer results
  than the human-readable command. Empty items indicate no visible matches.
- The export format is carryover-v2. Entries have scope, id, kind, content, evidence, created,
  expires, status and successor. Times use Unix seconds. Expiry and successor can be null.
  Active, superseded and tombstone states are serialized in lowercase. Expiry is evaluated
  when reading. Export is for backup only.
- `send --task DEST BODY --key KEY` returns a message ID. Retry with the same key,
  destination, kind and body. `inbox` returns an array with id, sender, body and kind
  (task or message). Review before acknowledging with `ack ID`. Only the original sender can
  request `status ID`, which returns id, kind and ack_count. Acknowledgement is a receipt.
  Send a separate result with evidence if the orchestrator needs completion tracking.

## Extensions

The Python package has no runtime dependency on Headroom, Ponytail, embeddings, an
API key, Claude CLI or another provider. The core uses SQLite indexes for project,
state and deduplication. Additional search indexes, compression, wiki generation,
graphs and editor adapters are outside this distribution. Any future extension should
consume a bounded, explicitly chosen result and require its own opt-in.
