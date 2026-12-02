# Architecture

OpenSchedule is a Python library with three ways to call it. All scheduling logic lives in `core/`. The MCP server, REST API, and command line are thin wrappers that convert JSON to Python objects, call a `core` function, and convert the result back. If you find scheduling logic outside `core/`, it is a bug.

```mermaid
flowchart TD
    agent["AI agents<br/>(Claude Code, Poke, ...)"] -->|"MCP: plan_schedule, validate_plan"| mcp["mcp/<br/>MCP server over stdio or HTTP"]
    service["Scripts and services"] -->|"HTTP + JSON"| api["api/<br/>REST API"]
    terminal["Terminal"] -->|"JSON on stdin"| cli["cli/<br/>command line"]
    api --> requests["api/schemas.py<br/>one request model per public function"]
    cli --> requests
    mcp --> core["core/<br/>scheduling functions, no I/O"]
    requests --> core
```

MCP offers agents only the two functions they need, because every tool an agent can see costs it tokens on every call. REST and the command line offer the four public functions in [`primitives.md`](primitives.md). The building blocks behind them stay in Python, since every function a transport serves is one more to keep working for its callers.

## Code map

| Path | What it does |
|---|---|
| `core/types.py` | Every input and output type, as immutable pydantic models |
| `core/planner.py` | `plan_schedule`: places every task and returns the calendar changes |
| `core/placement.py` | `suggest_placements`: ranks open slots for one task |
| `core/prepare.py` | `prepare_schedule`: policy, availability, and feasibility in one call |
| `core/availability.py` | Free time between busy events, within waking hours |
| `core/feasibility.py` | Whether the requested work can fit before placing anything |
| `core/validate.py` | `validate_plan`: every rule a finished plan must follow |
| `core/check.py` | `check_block`: validates one proposed block against a plan |
| `core/policy.py`, `core/doctrines/` | Scheduling styles (`default`, `pomodoro`, ...) and the user's overrides |
| `core/hints.py`, `core/tasks.py` | Block sizes per task and the time each task still needs |
| `core/time.py` | Timezone-aware date and interval helpers |
| `api/schemas.py` | Request models shared by REST and the CLI, each with a `run()` that calls its public function |
| `mcp/http.py`, `mcp/hosted.py` | HTTP serving, and the app Vercel runs |
| `asgi.py` | API key check and the rule against serving beyond localhost without one |

## How `plan_schedule` works

```mermaid
flowchart TD
    start["Tasks, busy events, earlier blocks, now"] --> prepare["Work out the policy, free time, and whether everything fits"]
    prepare --> keep["Keep earlier blocks that still fit"]
    keep --> place["Place what's left, task by task:<br/>dependencies first, then earliest deadline, then priority"]
    place --> check{"Anything broken or left over?"}
    check -->|"no"| done["Return the plan, calendar changes,<br/>unplaced tasks, and validation"]
    check -->|"yes, try again"| repair["Release blocks that broke ordering,<br/>give prerequisites earlier deadlines,<br/>and place stuck tasks first"]
    repair --> keep
```

The planner makes a few tries and returns the one that leaves the least high-priority work unplaced. When nothing on the calendar has changed, every earlier block is kept, so a revision only moves what it has to.

## Rules the code follows

1. **No side effects.** Functions take inputs and return outputs. They never read the clock, files, network, or environment, so callers pass `now` themselves and the same inputs always give the same result.
2. **Every time has a timezone.** Times without one are rejected, and the user's timezone is part of the policy rather than a server setting.
3. **Data is immutable.** All types are frozen pydantic models that reject unknown fields.
4. **Problems are data, not exceptions.** Each issue and each reason a request can't fit carries a `code`. Callers switch on the code instead of parsing messages.
5. **Fixed choices are typed.** Doctrine names, weekdays, and severities are `Literal` types, so adding a value is a deliberate API change.
6. **Categories are free text.** A misspelled category shows up as an `unknown_category` issue from `validate_plan` instead of an error.

## Adding a function

1. Add its input and output models to `core/types.py`, plus any new issue codes.
2. Write the function in a new module under `core/`, export it from `core/__init__.py`, and test it under `tests/core/`.
3. If callers outside Python need it, add a request model with a `run()` method to `api/schemas.py`, then a REST route in `api/app.py` and a command in `cli/main.py` that both call `req.run()`. Test each. Expose it over MCP in `mcp/server.py` only if agents need it directly.
4. Document it in [`primitives.md`](primitives.md), as a public function or a building block.

## What it deliberately leaves out

OpenSchedule stores nothing: no database, no history, no config files. The agent remembers the conversation, and the calendar holds the plan. It also never calls a language model. The agent decides what to schedule, and OpenSchedule checks that the result actually works.
