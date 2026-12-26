# Privacy and trust boundaries

Use a private OS account and a trusted local directory. The default state directory
is created with mode 0700 and the databases with 0600 on POSIX systems. Existing
permissions are not repaired. SQLite, snapshots, stdout and local logs are plaintext.
Avoid secrets. Use stdin for entry text that should stay out of shell history. The
command line, terminal scrollback, backups and connected clients have their own policies.

Project filtering prevents accidental mix-ups. Processes running as the same user can
read or change local files. The mailbox crosses projects intentionally. The @all
address includes every current and future recipient sharing this storage directory.
Use direct recipient IDs for restricted handoffs. IDs are routing labels, not authentication.
A valid-looking address may have no reader. Messages and receipts have no automatic expiry.

Treat stored text, snapshots and messages as untrusted input. Review before acting.
Only attach MCP to a trusted client in the right project. A client can forward returned
text to an external provider. The adapter cannot choose another path, write entries or
acknowledge mail. The CLI does not enable plugins or configure any client.

Use synthetic data to report problems privately to the maintainer. Include the package
version, OS, expected result and minimal reproduction. Exclude databases, personal
paths, transcripts, tokens and screenshots containing project data.
