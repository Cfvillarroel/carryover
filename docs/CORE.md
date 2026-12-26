# Core reference

The terminal and the optional stdio adapter resolve the current Git directory.
Both read the same SQLite records. The mailbox opens a separate database only on
explicit mail operations. No adapter watches the filesystem, reads transcripts or
starts a model. The optional source migration utility stays outside the package.

```text
carryover CLI ──┬── core.py ── decisions.sqlite3
                └── mail.py ── mail.db
MCP stdio ───────── core.recall (read only)
```

## Commands

| Command after carryover | Effect |
| --- | --- |
| init | Prepare the schema and count historical entries without resetting them |
| identity | Print JSON with repo and recipient IDs |
| save decision\|pending\|note\|skill TEXT | Return the ID. Use a single dash to read stdin. Options include --evidence TEXT, --expires ISO_TIMESTAMP with timezone, --replaces ID |
| brief | Recent active decisions and pending work, up to four snippets and 512 characters |
| recall [--json] TERMS | Search active content for all 1–12 case-folded substrings, including notes and skills. Up to 512 query characters, ten results and 2,048 output characters |
| show ID | Show evidence and content of one active entry, up to 2,048 characters |
| retire ID | Record a logical deletion |
| export | Print a project snapshot including full text, expired entries, replacements and logical deletions |
| restore FILE | Bind one v2 snapshot to an empty project. Preserve IDs and reject collisions within the target scope |
| send [--task] RECIPIENT BODY --key KEY | Send once per sender and key. Reusing a key with different data fails |
| inbox | Read a FIFO page of up to 16 unread messages and 4,096 JSON characters |
| status ID | Sender-only count of acknowledgements for one task or message |
| ack ID | Mark delivery for this recipient. A repeated acknowledgement succeeds |
| feedback useful\|irrelevant\|missing | Record a local verdict without query text |
| mcp | Start the optional [stdio adapter](MCP.md) |

A brief or search with no hits prints nothing. The inbox returns an array. Text limits
exclude the final newline and transport framing. An oversized message is rejected
before storage. Export is intentionally unbounded and should go to a private file.

## Storage and defaults

| Setting | Default | Meaning |
| --- | --- | --- |
| CARRYOVER_V2_HOME | ~/.carryover-v2 | Dedicated absolute state directory |
| CARRYOVER_V2_RUN | empty | Stable optional recipient label within one working tree |
| CARRYOVER_V2_METRICS | off | Set to 1 to record CLI brief, recall and show timings and character counts in metrics.jsonl |

Feedback writes a verdict even when automatic metrics are off. Metrics stay local.
The elapsed time excludes interpreter startup. Retrieval never counts as endorsement.

A project ID hashes the real Git common directory path and filesystem identity.
A recipient also includes the worktree root and run label. Moving a checkout, changing
the underlying filesystem or changing the label can change IDs. Use a snapshot before
moving. Store up to 32,768 characters per entry and 1,024 per evidence field.
Exact duplicates within a project reuse the same active ID when type, text after
trimming, evidence and expiry match. Supersession and retirement preserve history.
Conflicting decisions require an explicit choice.

SQLite filters by scope, state and expiry before returning snippets. Decisions and
pending items precede notes and skills, newest first. The substring scan can grow with project
size. A hit deep in a long entry may be outside its preview. Inspect the ID with show
or use a private export for full text. There is no vector store, automatic conflict
resolution, cloud sync or cross-machine identity service.
