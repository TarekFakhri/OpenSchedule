# Architecture

All logic lives in the pure `core/` package. The three transports only
translate shapes, so logic found in a transport is a bug.

```
                 ┌────────────────────────────────────────────────┐
                 │                openschedule.core               │
                 │                                                │
                 │  types · time · doctrines/ · discovery         │
                 │  policy · weekly_targets · hints · availability│
                 │  feasibility · prepare · placement · check     │
                 │  validate · describe                           │
                 └────────────┬───────────────────────────────────┘
                              │  pure functions, no I/O
              ┌───────────────┼───────────────┐
              │               │               │
        ┌─────▼─────┐    ┌────▼────┐    ┌─────▼─────┐
        │   mcp/    │    │   api/  │    │   cli/    │
        │stdio, HTTP│    │ FastAPI │    │   Typer   │
        └───────────┘    └─────────┘    └───────────┘
```

`openschedule.asgi` holds the bind and bearer-token guards shared by the
two HTTP transports.

## Invariants

1. **Pure functions.** Every primitive is `(inputs) -> output`: no I/O,
   globals, env reads, or `datetime.now()`. Callers supply any "now".
2. **Tz-aware time.** Every datetime carries tzinfo, and the timezone is
   a required `Policy` field rather than process config.
3. **Frozen models.** Inputs and outputs are frozen pydantic v2 models
   with `extra="forbid"`.
4. **Discriminated unions.** `ValidationIssue` and `InfeasibilityReason`
   discriminate on `code`, so callers switch on it instead of parsing
   strings.
5. **Closed `Literal` enums** for doctrine names, time of day, weekday,
   and severity. Adding a value is a deliberate API change.
6. **Free-form categories.** Typos surface as `UnknownCategoryIssue` from
   `validate_plan` rather than as input rejection.

## Request flow

Every transport follows the same path: pydantic parses the request into
typed models, the transport calls `openschedule.core.<primitive>`, and
the frozen result is serialized back to JSON.

## Adding a primitive

1. Add input and output models to `core/types.py`.
2. Add any new issue or reason variants to their union with a unique
   `code` literal.
3. Implement the function in a new `core/` module and re-export it from
   `core/__init__.py`.
4. Add unit tests under `tests/core/`.
5. Add a request envelope with a `run()` method to `api/schemas.py`; the
   REST route in `api/app.py` and the CLI command in `cli/main.py` both
   call `req.run()`, with a contract test for each. Expose it in
   `mcp/server.py` only if agents need it directly.
6. Document it in `docs/primitives.md`.

## Stateless by design

There is no run log, config file, or database. The agent keeps context
across turns, and anything worth remembering belongs in its calendar or
notes. Owning storage would force every consumer onto one schema.

## Model-free by design

The library never calls an LLM. It is the deterministic layer an agent
reasons over; the planning happens in the agent's harness.
