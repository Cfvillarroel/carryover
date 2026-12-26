# Reproduce the alpha

Run from the repository root with Git and Python 3.9+ including SQLite and zlib.
The offline build and tests use the standard library. The POSIX executable uses
python3 from PATH. Use disposable Git projects and synthetic data.

```sh
python3 tools/build.py
dist/carryover --version
python3 -B -m unittest discover -s tests -v
python3 tests/bench_core.py v2
```

For a Python environment, the optional wheel build requires pip, setuptools 77.0.3+
and wheel. The first command below may download build dependencies. With those
dependencies already available, add `--no-index --no-build-isolation`.

```sh
python3 -m pip wheel --no-deps --wheel-dir dist .
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps dist/carryover_core-2.0.0a1-py3-none-any.whl
.venv/bin/carryover --version
```

CI targets Python 3.9 and 3.12 on Linux and macOS. The matrix describes planned
checks. No remote CI or client certification is implied.

## Synthetic comparison

For the reference mode, use a full Git clone with commit dce5551, Bash and jq.
The runner extracts only three scripts and their store from the pinned revision
into a temporary directory. All test projects, data and homes are synthetic.

```sh
python3 tests/bench_core.py v1 v2 v2 v1
```

Local macOS run with Python 3.9.6. Each series warms up once and times 20 invocations
including interpreter startup. The two p95 values per mode are shown as a range.
V1 uses the bundled shell paths. V2 uses python -m carryover. Output counts exclude
framing and trailing newlines. An empty v2 inbox returns two characters, the JSON array.

| Operation | v1 characters | v2 characters | v1 p95 ms | v2 p95 ms |
| --- | ---: | ---: | ---: | ---: |
| SessionStart vs requested brief | 3030 | 422 | 222.8–225.0 | 116.5–117.1 |
| Search for migration | 2105 | 1911 | 132.1–133.5 | 117.8–121.5 |
| Empty inbox check | 0 | 2 | 176.6–185.6 | 122.7–123.5 |

Of 5,020 rows, 16 belong to the target project, four are general and 5,000 belong
to another project. For the brief, three decisions were marked relevant. Precision
was 3/16 in v1 and 3/3 in v2, with 3/3 recall for both. For the broad literal query
both returned ten matching rows out of 16 including all three decisions. This case
does not establish better general search quality. Test larger single-project stores
before relying on these timings.

The v1 manifest registers six commands across start, prompt, edit and stop. Its edit
fixture triggers one continuation. V2 registers zero hooks, causes zero automatic
rounds and injects zero text by default. Explicit CLI and MCP requests are separate.
No real inference calls, billed tokens, costs or long-term productivity were measured.

The offline contract test gives child processes a PATH with Git alone, denies Python
socket operations, shell launches and non-Git subprocesses through an audit hook,
and exercises CLI and stdio with planner and reviewer identities. This is a fixture
guard, not a network sandbox for arbitrary third-party clients.
