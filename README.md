# OpenSchedule

Deterministic scheduling primitives for AI agents, served over MCP, REST, and a CLI.

[![CI](https://github.com/TarekFakhri/OpenSchedule/actions/workflows/ci.yml/badge.svg)](https://github.com/TarekFakhri/OpenSchedule/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Your agent already reads your calendar and talks to you. OpenSchedule does
the part it shouldn't improvise: finding free time, checking that the work
fits, ranking where each block goes, and validating the finished plan
against your rules. Every function is pure, with no model calls, I/O, or
clock reads, so the same inputs always give the same answer.

## How an agent uses it

You text an assistant like [Poke](https://poke.com): *"Next three days:
finish the review slides, rehearse once they're done, file taxes by
Thursday, gym twice."*

```
calendar.list_events(...)                         busy windows
openschedule.prepare_schedule(tasks, busy, ...)   policy, free time, feasibility
    infeasible? ask the user what to drop or move
openschedule.suggest_placements(task, ...)        ranked slots, per task
openschedule.check_block(candidate, ...)          before committing each block
openschedule.validate_plan(plan, ...)             final pass
calendar.create_event(...)                        per block
```

The agent supplies judgment and conversation. OpenSchedule guarantees that
rehearsal never lands before the slides, nothing overlaps a meeting, and
blocks respect the chosen doctrine's sizes, breaks, and waking hours.
Issues come back as typed variants with a `code` to switch on and a
`suggested_fix` to show the user.

## Primitives

| | |
|---|---|
| `prepare_schedule` | policy, hinted tasks, availability, and feasibility in one call |
| `list_doctrines`, `describe_doctrine` | enumerate scheduling philosophies |
| `derive_policy` | project a doctrine and sparse overrides into a `Policy` |
| `derive_weekly_targets` | roll per-task minutes up into per-category targets |
| `apply_session_hints` | fill block sizes from the doctrine |
| `compute_availability_windows` | annotated free intervals |
| `feasibility_report` | go/no-go with structured reasons |
| `suggest_placements` | ranked slots for one task, with reason codes |
| `check_block` | pre-flight one block and offer alternatives |
| `validate_plan` | full-plan check; never raises |
| `describe_policy` | human-readable policy summary |

Signatures and issue codes: [`docs/primitives.md`](docs/primitives.md).

## Doctrines

`default`, `pomodoro`, `ultradian`, `deep_work`, and `buffered` set block
sizes, breaks, buffers, and weekend rules. See
[`docs/doctrines.md`](docs/doctrines.md).

## Connect

**Poke or any remote MCP client.** Deploy to Vercel's free tier, set
`OPENSCHEDULE_API_KEY`, and add `https://<project>.vercel.app/mcp` with
that key as a bearer token.

[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2FTarekFakhri%2FOpenSchedule&env=OPENSCHEDULE_API_KEY&envDescription=Bearer%20token%20that%20MCP%20clients%20must%20send)

**Claude Code and other local clients:**

```bash
claude mcp add openschedule -- \
    uvx --from "openschedule[mcp] @ git+https://github.com/TarekFakhri/OpenSchedule" openschedule-mcp
```

Tunnels, REST, the CLI, and library installs are covered in
[`docs/transports.md`](docs/transports.md).

## Example

```python
from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule import core
from openschedule.core.types import BusyWindow, Task, TimeRange

NYC = ZoneInfo("America/New_York")


def at(day: int, hour: int = 0) -> datetime:
    return datetime(2026, 5, day, hour, tzinfo=NYC)


context = core.prepare_schedule(
    tasks=[
        Task(id="slides", title="Finish review slides", estimated_minutes=180),
        Task(id="rehearse", title="Rehearse", estimated_minutes=60, depends_on=("slides",)),
    ],
    busy=[BusyWindow(start=at(25, 9), end=at(25, 17), title="Work")],
    range=TimeRange(start=at(25), end=at(28)),
    timezone="America/New_York",
    doctrine="ultradian",
)
print("feasible:", context.feasibility.feasible)

slides = context.tasks[0]
for slot in core.suggest_placements(slides, context.availability, context.policy, limit=3):
    print(slot.start, slot.end, round(slot.score, 2))
```

## Design

All logic lives in a pure `core` package of frozen pydantic models and
functions; the MCP, REST, and CLI transports are thin wrappers over it.
See [`docs/architecture.md`](docs/architecture.md).

## Development

```bash
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pre-commit install
```

## License

[MIT](LICENSE)
