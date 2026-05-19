# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

OpenSchedule v2 is a **model-free scheduling primitives library**. Pure deterministic functions help an agent (a) avoid scheduling mistakes, (b) reason about feasibility before drafting, and (c) plan according to named doctrines. Exposed via three transports: MCP (primary), REST API, CLI. **No LLM call ever lives inside this code** — the agent in the user's harness does all thinking.

The legacy v1 implementation (custom OpenAI planner, Google Calendar adapter, Notion writer, FastAPI orchestration) lives at git tag `v1`.

## Commands

This project uses **uv** for environment and dependency management.

```bash
uv sync --extra dev          # install everything for development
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
uv run python -m openschedule.mcp     # stdio MCP server
uv run python -m openschedule.api     # REST API on 127.0.0.1:8000
uv run openschedule --help            # CLI
```

## Architecture

`src/openschedule/` is split into a pure `core/` package and three transport packages (`mcp/`, `api/`, `cli/`) that are thin wrappers calling into core. **All logic lives in `core/`. Any logic in a transport is a bug.**

- `core/types.py` — frozen pydantic v2 models (Task, BusyWindow, Plan, Policy, Doctrine, AvailabilityWindow, RankedSlot, …).
- `core/errors.py` — discriminated-union error variants (`InfeasibilityReason`, `ValidationIssue`) with `Field(discriminator="code")` so agents switch on enum codes, not strings.
- `core/time.py` — pure datetime/interval helpers. No clock reads.
- `core/doctrines/` — one frozen `Doctrine` constant per file (`default`, `pomodoro`, `ultradian`, `deep_work`, `buffered`).
- `core/{discovery,policy,hints,availability,feasibility,placement,check,validate,describe}.py` — one primitive per file (mostly).

Determinism invariants (don't break these):

- All public functions are pure: `(inputs) -> output`. No I/O, no globals, no env reads, no `datetime.now()`.
- All datetimes are tz-aware. Timezone is a required field on `Policy`, never process-level config.
- Categories are free-form strings — no closed enum. Typos surface as `UnknownCategoryIssue` from `validate_plan`, not via input rejection.
- Outputs are tuples (immutable, hashable). Public APIs accept `Sequence[X]` and convert internally.

## Adding a primitive

1. Add the input/output pydantic models to `core/types.py` (frozen, `extra="forbid"`).
2. Add error variants (if any) to `core/errors.py` with a unique `code` Literal.
3. Implement the function in a new file under `core/` (one primitive per file unless trivially related).
4. Add unit tests under `tests/core/`. Use JSON fixtures from `tests/fixtures/` for non-trivial inputs.
5. Register the primitive in `src/openschedule/mcp/server.py`, `src/openschedule/api/app.py`, and `src/openschedule/cli/main.py`. The transport additions are 5–10 lines each.
6. Add a section to `docs/primitives.md`.

## Repo conventions

- Frozen pydantic models with `extra="forbid"`. Mutable state is a code smell here.
- Tuples for outputs, `Sequence` for inputs.
- Discriminated unions for error/issue families. Never return string error codes that callers parse.
- One primitive per file in `core/`. Helpers shared across primitives go in `core/time.py` or a new shared module.
- Tests as JSON fixtures in `tests/fixtures/` so they double as documentation examples.
- `mypy --strict` must pass on `src/` and `tests/`.
- Branches commit in green states only — every commit must pass `pytest`, `ruff check`, `ruff format --check`, `mypy`.

## Out of scope

- Any LLM call inside the library. (Agents in harnesses do planning.)
- Persistence / run log. (Agents have conversation context; if persistence is needed it lives in the harness.)
- Calendar/Notion/Obsidian adapters. (Bring your own MCP.)
- HTTP MCP transport, REST auth. (v0.2.)
