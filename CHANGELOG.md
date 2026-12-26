# Changelog

## 2.0.0a1 · Alpha prerelease

Carryover now starts with an empty local store. Save decisions with evidence,
review pending work and retrieve a short project brief on demand. The portable
CLI needs Python and Git. A read-only MCP adapter and local mailbox are optional.

- Added expiry, explicit replacement, retirement and per-project snapshots.
- Added inert skills, structured CLI search and retry-safe local tasks and messages with individual acknowledgements for broadcasts.
- Separated worktree recipients from shared project history.
- Removed automatic context injection, end-of-session prompts, model calls,
  pre-push generation and client installers from the new distribution.
- Retired v1 aliases, graph, vault, proxy, dashboard and plugin bundles from this
  release. Existing installations and data remain independent.

**Upgrade guidance.** Start side by side. Test a disposable project before
[selectively migrating notes](docs/MIGRATION.md). The alpha has no network sync,
automatic cleanup or verified third-party client support.

**Before beta.** Validate the read-only adapter with a real client and collect useful,
irrelevant and missing results in a small pilot. Review the [benchmark](docs/DEVELOPMENT.md)
and rehearse rollback before recommending migration.
