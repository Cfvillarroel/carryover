# Carryover

[Español](README.es.md) · **2.0.0a1 · alpha prerelease**

Pick up a Git project where you left off. Record a decision and its source, keep open
work visible, and retrieve only what you ask for. Use the same local history from a
terminal or a read-only MCP client.

Carryover starts empty. It runs on demand, registers no hooks and requires no account,
model, proxy or background service. Existing installations stay separate.

Developers and orchestrators can pass decisions and reusable procedures between
tools, assign a review and check delivery. Planning and execution stay with your
orchestrator. The [integration matrix](docs/ADAPTERS.md) separates local tests
from pending adapters for Codex, Claude, Grok and Devin.

> **Using v1?** Keep your linked checkout at tag `v1.23.0`. Do not run
> `carryover update` or pull master there. Use a separate checkout for this alpha.
> [Recovery and migration](docs/MIGRATION.md)

## Start in a disposable project

From the root of this source checkout, use Python 3.9+ with SQLite, Git and a POSIX
shell. This builds a single executable locally with the standard library. The temporary
state directory keeps the example separate from any regular use.

```sh
python3 tools/build.py
export PATH="$PWD/dist:$PATH"
demo=$(mktemp -d)
export CARRYOVER_V2_HOME="$demo/state"
git init -q "$demo/project"
cd "$demo/project"
carryover init
```

Use a fresh shell for regular use. Put the built executable on your PATH and run
`carryover init` in your project. The default directory is `~/.carryover-v2`.
For isolated Python packaging and validation see [Development](docs/DEVELOPMENT.md).

## Three workflows

**Resume work.** A brief shows current decisions and pending items. Notes appear in searches.

```sh
old=$(carryover save decision "Ship on Friday" --evidence plan-1)
carryover save pending "Check the release notes"
carryover save note "Release checklist lives in docs"
carryover brief
carryover recall checklist
```

**Change a decision.** The Friday entry stays in history and leaves active search.

```sh
carryover save decision "Ship on Monday" --replaces "$old" --evidence plan-2
carryover recall ship
```

**Coordinate two local processes.** The planner sends a task. The reviewer
retrieves the procedure and acknowledges receipt. Completion remains a separate step.

```sh
export CARRYOVER_V2_RUN=planner
carryover save skill "Check the offline build" --evidence guide-1
recipient=$(CARRYOVER_V2_RUN=reviewer carryover identity | python3 -c 'import json,sys; print(json.load(sys.stdin)["recipient"])')
message=$(carryover send --task "$recipient" "Review the build" --key review-1)
CARRYOVER_V2_RUN=reviewer carryover inbox
CARRYOVER_V2_RUN=reviewer carryover recall --json offline
CARRYOVER_V2_RUN=reviewer carryover ack "$message"
carryover status "$message"
```

Expect `ack_count` equal to 1. A skill is stored text and never runs automatically.

## Boundaries

A brief contains at most 512 characters. A search returns at most 2,048. Matching is
literal. Linked worktrees share decisions, independent clones have separate histories.
The optional mailbox spans the local account. Anyone with filesystem access can read
the plaintext databases. A connected client may send results to its own model.

- [CLI, configuration and architecture](docs/CORE.md)
- [Read-only MCP](docs/MCP.md) · [Privacy and security](SECURITY.md)
- [Moving from v1 and rolling back](docs/MIGRATION.md)
- [Reproduction and measurements](docs/DEVELOPMENT.md) · [Release notes](CHANGELOG.md)
- [MIT license](LICENSE)
