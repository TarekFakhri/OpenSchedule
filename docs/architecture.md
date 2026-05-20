# Architecture

OpenSchedule is split into a pure **`core/`** package and three transports
that wrap it. Every primitive lives in `core/`. Transports add no logic —
just shape translation. **If you find logic in a transport, that's a bug.**

```
                 ┌────────────────────────────────────────────────┐
                 │                openschedule.core               │
                 │                                                │
                 │  types · time · doctrines/ · discovery         │
                 │  policy · weekly_targets · hints · availability│
                 │  feasibility · placement · check · validate    │
                 │  describe                                      │
                 └────────────┬───────────────────────────────────┘
                              │  (pure functions, no I/O)
              ┌───────────────┼───────────────┐
              │               │               │
        ┌─────▼─────┐    ┌────▼────┐    ┌─────▼─────┐
        │   mcp/    │    │   api/  │    │   cli/    │
        │  stdio    │    │ FastAPI │    │  Typer    │
        └───────────┘    └─────────┘    └───────────┘
```

## Determinism invariants

These are the load-bearing properties that let agents trust this library:

1. **Pure functions only.** Every primitive is `(inputs) -> output`. No I/O,
   no globals, no env reads, no `datetime.now()` calls. The agent supplies
   any "now" it needs.
2. **Tz-aware time everywhere.** All datetimes carry tzinfo. Timezone is a
   required field on `Policy`, not a process-level config.
3. **Frozen, hashable models.** Inputs and outputs are frozen pydantic v2
   with `extra="forbid"`.
4. **Discriminated unions for issues.** `ValidationIssue` and
   `InfeasibilityReason` are `Annotated[..., Field(discriminator="code")]`.
   Switch on `code`, never parse strings.
5. **Closed `Literal` enums** for doctrine names, time-of-day, weekday,
   severity. Adding a value is a deliberate API change.
6. **Free-form category strings.** Categories aren't enumerated; typos
   surface as `UnknownCategoryIssue` (severity `warn`) from `validate_plan`,
   not as input rejection.

## How a request flows

For an MCP tool call, an HTTP POST, or a CLI invocation, the path is the
same:

```
Transport receives request
      ↓
Pydantic parses into a typed model (rejects extras / wrong types)
      ↓
Transport calls openschedule.core.<primitive>(...)
      ↓
core function runs deterministic logic, returns frozen pydantic
      ↓
Transport serializes via model_dump_json() → wire
```

## Adding a primitive

1. Add the input/output models to `core/types.py`. Frozen, `extra="forbid"`.
2. If the primitive can produce structured issues or reasons, add a new
   variant to the appropriate discriminated union (use a unique `code`
   `Literal`).
3. Implement the function in a new file under `core/`. One primitive per
   file unless trivially related. Re-export it from `core/__init__.py`.
4. Add unit tests under `tests/core/`. Use JSON fixtures for non-trivial
   inputs.
5. Wire it into the three transports:
   - `src/openschedule/mcp/server.py` — one `@app.tool()` decorated function.
   - `src/openschedule/api/app.py` — one `POST /v1/<name>` route + a
     request envelope in `api/schemas.py`.
   - `src/openschedule/cli/main.py` — one `@app.command("kebab-name")`.
   The transport wrappers should be one or two lines each.
6. Add a section to `docs/primitives.md` and a contract test
   (`tests/mcp/test_server.py`, `tests/api/test_routes.py`,
   `tests/cli/test_commands.py`).

## No persistence — by design

OpenSchedule is stateless. There is no run log, no per-user config file,
no database. The agent in your harness has conversation context; if you
need to remember last week's plan, persist it in your harness or your
calendar / notes / Obsidian / Notion. Pulling that responsibility into
this library would force every consumer to adopt our schema and storage.

## No LLM calls — by design

There are no LLM calls anywhere in OpenSchedule. The library is the
deterministic substrate the agent reasons over; the agent itself lives in
the harness (Claude Code, Claude Cowork, your custom Claude Agent SDK
script). This is what `core/` being pure earns you.
