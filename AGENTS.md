# AGENTS.md

Guidance for AI coding agents working in this repository.

## Project

OpenSchedule is a scheduling library for AI agents. Its functions are deterministic: they check whether work fits, place it on a calendar, and validate the result, so an agent doesn't have to get the arithmetic right itself. It is served over MCP, a REST API, and a CLI. **The library never calls a language model.** The agent using it does all the reasoning.

## Commands

The project uses **uv**.

```bash
uv sync                      # install everything for development
uv run pytest                # tests
uv run pytest -k test_name   # one test
uv run ruff check            # lint
uv run ruff format           # format
uv run ruff format --check   # format check, as CI runs it
uv run mypy                  # strict type check
uv run pre-commit install    # one-time: install git hooks
uv run pre-commit run --all-files
```

Run it locally:

```bash
uv run openschedule-mcp                     # MCP over stdio
uv run openschedule-mcp --transport http    # MCP over HTTP at 127.0.0.1:8000/mcp
uv run openschedule-api                     # REST API on 127.0.0.1:8000
uv run openschedule --help                  # CLI
```

## Architecture

All logic lives in `src/openschedule/core/`. The `mcp/`, `api/`, and `cli/` packages only convert between JSON and `core` calls. **Logic outside `core/` is a bug.** See `docs/architecture.md` for the diagrams.

- `core/types.py`: frozen pydantic models for every input and output, including the `ValidationIssue` and `InfeasibilityReason` unions keyed on `code`.
- `core/planner.py`: `plan_schedule`, the main entry point. It keeps earlier blocks that still fit, places the rest, and repairs failed attempts.
- `core/placement.py`, `core/availability.py`, `core/feasibility.py`, `core/check.py`, `core/prepare.py`, `core/policy.py`, `core/hints.py`, `core/weekly_targets.py`, `core/describe.py`: one public function each. `core/validate.py` holds `validate_plan` and `validate_with_policy`, and `core/discovery.py` holds `list_doctrines` and `describe_doctrine`.
- `core/tasks.py` and `core/time.py`: helpers shared across functions. `core/errors.py`: the few exceptions that do raise, such as `UnknownDoctrineError`.
- `core/doctrines/`: one `Doctrine` constant per file (`default`, `pomodoro`, `ultradian`, `deep_work`, `buffered`). The `default` doctrine stays neutral: no weekend cap and no buffer beyond the user's break.
- `api/schemas.py`: one request model per public function (`plan_schedule`, `validate_plan`, `describe_doctrine`), each with a `run()` that REST and the CLI both call. The other `core` functions are building blocks for Python callers and are not served.
- `mcp/server.py`: exposes only `plan_schedule` and `validate_plan`, because agents pay tokens for every tool they can see.
- `asgi.py`: the API key check, and the rule that HTTP serving beyond localhost requires `OPENSCHEDULE_API_KEY`. `mcp/hosted.py` is the app Vercel runs, through `deploy/vercel_app.py` because Vercel resolves entrypoints from the repo root.

Rules that must hold:

- Public functions are pure. No I/O, globals, environment reads, or `datetime.now()`. Callers pass `now`.
- Every datetime has a timezone. The user's timezone is a `Policy` field, never process config.
- Categories are free text. Typos surface as `unknown_category` from `validate_plan` rather than as input errors.
- Outputs are tuples. Inputs accept any `Sequence`.

## Adding a function

1. Add input and output models to `core/types.py` (frozen, `extra="forbid"`), plus any new issue codes.
2. Implement it in a new `core/` module and export it from `core/__init__.py`.
3. Test it under `tests/core/`.
4. Only if callers outside Python need it: add a request model with `run()` to `api/schemas.py`, a REST route in `api/app.py`, a CLI command in `cli/main.py`, and a contract test per transport under `tests/{api,cli}/`. Expose it in `mcp/server.py` only if agents need it directly.
5. Document it in `docs/primitives.md`, as a public function or a building block.

## Conventions

- Problems are returned as typed issues with a `code`, never as strings callers parse.
- Realistic JSON inputs live in `examples/` and double as documentation. Examples use neutral personas, never personal details.
- `mypy --strict` passes on `src/` and `tests/`, and every commit passes `pytest`, `ruff check`, `ruff format --check`, and `mypy`.
- Commit messages are one short line.
- Markdown puts each paragraph or list item on one line; the renderer wraps it.

## Out of scope

- Language model calls inside the library.
- Storage of any kind. The agent keeps the conversation and the calendar keeps the plan.
- Calendar or notes integrations. Agents bring their own MCP servers for those.
- OAuth. HTTP access uses bearer API keys.
