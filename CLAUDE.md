# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

OpenSchedule v2 is a **model-free scheduling primitives library**. Pure deterministic functions help an agent (a) avoid scheduling mistakes, (b) reason about feasibility before drafting, and (c) plan according to named doctrines. Exposed via three transports: MCP (primary), REST API, CLI. **No LLM call ever lives inside this code** — the agent in the user's harness does all thinking.

The legacy v1 implementation (custom OpenAI planner, Google Calendar adapter, Notion writer, FastAPI orchestration) lives at git tag `v1`.

## Commands

This project uses **uv** for environment and dependency management.

```bash
uv sync                     # install everything for development
uv run pytest                # tests
uv run pytest -k test_name   # one test
uv run ruff check            # lint
uv run ruff format           # format
uv run ruff format --check   # CI-style format gate
uv run mypy                  # type-check (strict, configured in pyproject.toml)
uv run pre-commit install    # one-time: install git hooks
uv run pre-commit run --all-files
```

Run a transport locally:

```bash
uv run openschedule-mcp                     # stdio MCP server
uv run openschedule-mcp --transport http    # streamable HTTP on 127.0.0.1:8000/mcp
uv run openschedule-api                     # REST API on 127.0.0.1:8000
uv run openschedule --help                  # CLI
```

## Architecture

`src/openschedule/` is split into a pure `core/` package and three transport packages (`mcp/`, `api/`, `cli/`) that are thin wrappers calling into core. **All logic lives in `core/`. Any logic in a transport is a bug.**

- `core/types.py` — frozen pydantic v2 models, including the `InfeasibilityReason` and `ValidationIssue` discriminated unions (`Field(discriminator="code")`) so agents switch on codes, not strings.
- `core/errors.py` — the few exceptions that genuinely raise (e.g. `UnknownDoctrineError`).
- `core/time.py` — pure datetime/interval helpers. No clock reads.
- `core/doctrines/` — one frozen `Doctrine` constant per file (`default`, `pomodoro`, `ultradian`, `deep_work`, `buffered`).
- `core/{discovery,policy,hints,availability,feasibility,prepare,placement,check,validate,describe}.py` — one primitive per file (mostly).
- `asgi.py` — loopback-or-API-key bind guard and bearer-token middleware shared by the HTTP transports. `OPENSCHEDULE_API_KEY` is read only in entrypoints.
- `mcp/hosted.py` — module-level ASGI app for serverless hosts (Vercel via `[tool.vercel]`); refuses to load without a key.

Determinism invariants (don't break these):

- All public functions are pure: `(inputs) -> output`. No I/O, no globals, no env reads, no `datetime.now()`.
- All datetimes are tz-aware. Timezone is a required field on `Policy`, never process-level config.
- Categories are free-form strings — no closed enum. Typos surface as `UnknownCategoryIssue` from `validate_plan`, not via input rejection.
- Outputs are tuples (immutable, hashable). Public APIs accept `Sequence[X]` and convert internally.

## Adding a primitive

1. Add the input/output pydantic models to `core/types.py` (frozen, `extra="forbid"`).
2. Add issue or reason variants (if any) to their union in `core/types.py` with a unique `code` Literal.
3. Implement the function in a new file under `core/` (one primitive per file unless trivially related).
4. Add unit tests under `tests/core/` and a contract test per transport under `tests/{mcp,api,cli}/`.
5. Add a request envelope with a `run()` method to `src/openschedule/api/schemas.py`, then expose it as a REST route in `api/app.py` and a CLI command in `cli/main.py` that both call `req.run()`. Add it to `mcp/server.py` only if agents need it directly; MCP stays deliberately small.
6. Add a section to `docs/primitives.md`.

## Repo conventions

- Frozen pydantic models with `extra="forbid"`. Mutable state is a code smell here.
- Tuples for outputs, `Sequence` for inputs.
- Discriminated unions for error/issue families. Never return string error codes that callers parse.
- One primitive per file in `core/`. Helpers shared across primitives go in `core/time.py` or a new shared module.
- Realistic JSON inputs live in `examples/` and double as documentation.
- `mypy --strict` must pass on `src/` and `tests/`.
- Branches commit in green states only — every commit must pass `pytest`, `ruff check`, `ruff format --check`, `mypy`.

## Out of scope

- Any LLM call inside the library. (Agents in harnesses do planning.)
- Persistence / run log. (Agents have conversation context; if persistence is needed it lives in the harness.)
- Calendar/Notion/Obsidian adapters. (Bring your own MCP.)
- OAuth. (Bearer API keys only.)
