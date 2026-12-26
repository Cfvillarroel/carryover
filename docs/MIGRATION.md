# A clean start and an optional bridge

Use a new checkout or a separate directory. Keep the original v1 checkout in place if
installed links still point there. Check your command resolution with `command -v carryover`.
An existing shell function may take precedence. Use the absolute path of the new
executable to avoid ambiguity. New installations need no migration.

The v2 package includes no old hooks, proxy routing, configuration, plugin manifests,
dashboard, playbooks, wiki generators, Obsidian graph or automatic save prompts.
It never switches these off in an earlier installation. Existing hosts can still
run their own hooks. Check them separately before a real pilot. Old CLI aliases and
MCP write tools have no drop-in compatibility.

## Preserve a linked v1 installation

The classic updater pulls the branch before running its installer. A pull of v2
removes the files used by v1 symlinks. In an existing clean v1 checkout, first
check `git status --short` and `git rev-parse --verify refs/tags/v1.23.0`. Preserve
local changes separately. With a clean tree, `git switch --detach v1.23.0` pins the
old files or restores them after an accidental pull. This leaves the branch and
local data intact. Avoid the old updater while pinned. If the tag is unavailable
or local changes conflict, stop and inspect rather than forcing the switch.

## Bring over a reviewed entry

Use the optional utility **from the source tree**. Work with a private, offline copy
of a v1 JSON array. Review the source ID, project label and content yourself. A label
alone may be ambiguous. Use a temporary v2 directory first. This example assumes a
reviewed file and runs from the target Git project.

```sh
export CARRYOVER_V2_HOME="$(mktemp -d)"
bridge=/path/to/carryover/tools/migrate.py
python3 "$bridge" /private/reviewed.json --repo demo --id selected-id
# Verify target, count and digest. Repeat --id for additional reviewed entries.
python3 "$bridge" /private/reviewed.json --repo demo --id selected-id --apply PREVIEW_DIGEST
carryover recall selected-term
```

The preview writes nothing. Its digest binds the target, source label, IDs, content
and expiry. Apply rejects a changed selection, inactive or expired entries, messages,
duplicates and previously imported IDs. All selected entries commit together.
Only reviewed content and supported expiry are carried over as notes. Evidence records
a hash of the original label and ID. The local migrations table records the batch digest,
source hash, target scope, new ID and time. Keep the private original for the remaining
metadata and history. The bridge does not import structured facts separately, identities,
credentials, caches, configuration, inbox, wikis or embeddings.

## Snapshot and rollback

```sh
umask 077
backup=$(mktemp)
carryover export > "$backup"
CARRYOVER_V2_HOME="$(mktemp -d)" carryover restore "$backup"
```

A v2 snapshot contains full project history and evidence. Restore targets an empty
project only and preserves IDs. It excludes the migration audit table, measurements and
mail. For a complete backup, stop all writers and copy the entire private state directory,
including SQLite sidecars. Store it securely. To roll back a pilot, close its MCP process,
remove its PATH override and return to the original directory or state setting. Retain
the pilot directory for review. No reverse synchronization takes place. To withdraw a
single entry use `carryover retire ID`. This retains the historical text.

## Inicio limpio y reversión

Mantén el checkout anterior si hay enlaces que apuntan a él. La v2 no importa datos
automáticamente ni desactiva hooks existentes. Prueba con un directorio temporal y
comprueba la ruta del ejecutable. Para migrar, elige los ID revisados de una copia
privada y verifica el destino y el resumen de la vista previa. Solo se incorporan notas.
Para volver atrás, cierra el proceso MCP de prueba y recupera el PATH y directorio de
datos anteriores. Conserva la carpeta del piloto y el original. El respaldo de proyecto
no incluye la bandeja, las métricas ni la tabla de auditoría.
