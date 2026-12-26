# Carryover

[English](README.md) · **2.0.0a1 · versión preliminar alfa**

Retoma un proyecto Git con sus decisiones y pendientes a mano. Guarda el motivo y la
fuente de cada decisión. Consulta el historial desde la terminal o mediante un cliente
MCP de solo lectura.

Carryover empieza vacío y funciona a pedido. No registra hooks ni requiere cuenta,
modelo, proxy o servicio en segundo plano. Las instalaciones anteriores quedan separadas.

Un desarrollador o un orquestador puede compartir decisiones y procedimientos entre
herramientas, asignar una revisión y comprobar su recepción. El orquestador conserva
la planificación y la ejecución. La [matriz de integración](docs/ADAPTERS.md) distingue
las pruebas locales de los adaptadores pendientes para Codex, Claude, Grok y Devin.

> **¿Usas v1?** Mantén el checkout enlazado en la etiqueta `v1.23.0`. Evita
> `carryover update` y actualizar master en esa carpeta. Prueba esta alfa en otra copia.
> [Recuperación y migración](docs/MIGRATION.md)

## Primera prueba en un proyecto temporal

Desde la raíz del código fuente necesitas Python 3.9+ con SQLite, Git y una terminal
POSIX. El primer comando construye un ejecutable con la biblioteca estándar. El ejemplo
guarda todo en un directorio temporal independiente.

```sh
python3 tools/build.py
export PATH="$PWD/dist:$PATH"
demo=$(mktemp -d)
export CARRYOVER_V2_HOME="$demo/state"
git init -q "$demo/project"
cd "$demo/project"
carryover init
```

Para uso habitual, abre otra terminal, agrega el ejecutable a tu PATH y ejecuta
`carryover init` en tu proyecto. Por defecto guarda los datos en `~/.carryover-v2`.
La [guía de desarrollo](docs/DEVELOPMENT.md) cubre el paquete Python y su validación.

## Tres recorridos

**Retomar el trabajo.** El resumen muestra decisiones vigentes y pendientes.
Las notas aparecen al buscarlas.

```sh
old=$(carryover save decision "Publicar el viernes" --evidence plan-1)
carryover save pending "Revisar las notas de lanzamiento"
carryover save note "La lista de verificación está en docs"
carryover brief
carryover recall verificación
```

**Cambiar una decisión.** La entrada del viernes queda en el historial y sale de las búsquedas activas.

```sh
carryover save decision "Publicar el lunes" --replaces "$old" --evidence plan-2
carryover recall publicar
```

**Coordinar dos procesos locales.** El planificador deja una tarea. El revisor
consulta el procedimiento y confirma la recepción. El acuse no acredita ejecución.

```sh
export CARRYOVER_V2_RUN=planner
carryover save skill "Verifica el paquete offline" --evidence guide-1
recipient=$(CARRYOVER_V2_RUN=reviewer carryover identity | python3 -c 'import json,sys; print(json.load(sys.stdin)["recipient"])')
message=$(carryover send --task "$recipient" "Revisar el paquete" --key review-1)
CARRYOVER_V2_RUN=reviewer carryover inbox
CARRYOVER_V2_RUN=reviewer carryover recall --json offline
CARRYOVER_V2_RUN=reviewer carryover ack "$message"
carryover status "$message"
```

El resultado incluye `ack_count` igual a 1. El procedimiento es texto y nunca se ejecuta automáticamente.

## Límites

El resumen admite 512 caracteres y cada búsqueda 2.048. La coincidencia es literal.
Los worktrees vinculados comparten decisiones y los clones independientes conservan
historiales separados. La bandeja opcional abarca la cuenta local. Las bases se guardan
sin cifrado propio. Un cliente conectado podría enviar resultados a su modelo.

- [CLI, configuración y arquitectura](docs/CORE.md)
- [MCP de lectura](docs/MCP.md) · [Privacidad y seguridad](SECURITY.md)
- [Migración desde v1 y reversión](docs/MIGRATION.md)
- [Pruebas y mediciones](docs/DEVELOPMENT.md) · [Notas de lanzamiento](CHANGELOG.md)
- [Licencia MIT](LICENSE)
