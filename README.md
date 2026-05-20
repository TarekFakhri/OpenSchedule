# OpenSchedule

> Model-free scheduling primitives for agentic schedulers — exposed via MCP, REST, and CLI.

[![CI](https://img.shields.io/badge/CI-passing-brightgreen)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/lint-ruff-46aef7)](https://docs.astral.sh/ruff/)
[![Mypy](https://img.shields.io/badge/types-mypy%20strict-2A6DB2)](https://www.mypy-lang.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

OpenSchedule is the deterministic substrate an agent reasons over when it plans your week. It does not call an LLM. It does not own your calendar or your notes. It exposes eleven pure primitives — derive a policy, compute availability, rank placements, validate a plan — that an agent in your harness (Claude Code, Claude Cowork, your custom Claude Agent SDK script) calls to avoid scheduling mistakes and plan according to a chosen *doctrine* (default, pomodoro, ultradian, deep_work, buffered).

Pair it with a calendar MCP and a notes MCP. Bring your own.

## Why no LLM in the library

The library is the part you can trust without prompting. Every function is `(inputs) -> output`: same inputs always produce the same outputs, no I/O, no clock reads, no model calls. Frontier models in agentic harnesses are already better at the planning step than a bespoke prompt + retry loop, and your calendar/notes provider already has an MCP. What's left for OpenSchedule to add is the deterministic constraint logic an agent shouldn't have to re-derive in-prompt every run.

## Primitives

| | |
|---|---|
| `list_doctrines`, `describe_doctrine` | enumerate scheduling philosophies |
| `derive_weekly_targets` | aggregate per-task minute requests into per-category targets |
| `derive_policy` | project a doctrine + sparse overrides into a `Policy` |
| `apply_session_hints` | enrich tasks with doctrine block sizes (idempotent) |
| `compute_availability_windows` | annotated free intervals: time-of-day, weekend, preceded/succeeded by busy, fits-min-block-for, suggested-split |
| `feasibility_report` | up-front go/no-go with structured `InfeasibilityReason` variants |
| `suggest_placements` | rank candidate slots for one task with `PlacementReason` codes |
| `check_block` | per-block pre-flight; offers alternatives when a candidate fails |
| `validate_plan` | full-plan check; returns structured `ValidationIssue` variants — never raises |
| `describe_policy` | structured human-readable summary |

Switch on the `code` field of every issue and reason. **Never parse strings.**

See [`docs/primitives.md`](docs/primitives.md) for signatures and examples.

## Doctrines

| Doctrine | Use when |
|---|---|
| `default` | balanced defaults — start here |
| `pomodoro` | shallow execution work; consistency beats deep focus |
| `ultradian` | 90-minute focus + 20-minute recovery cycles |
| `deep_work` | weeks dominated by cognitively demanding tasks |
| `buffered` | interrupt-heavy weeks; 15-minute transition buffers |

See [`docs/doctrines.md`](docs/doctrines.md) for the full hint matrix.

## Install

```bash
# Claude Code (recommended)
claude mcp add openschedule -- uvx openschedule-mcp

# Python library
pip install openschedule

# With the MCP server / REST API / CLI
pip install 'openschedule[all]'
```

See [`docs/transports.md`](docs/transports.md) for Claude Cowork, REST, and CLI install paths.

## 60-second example

```python
from datetime import datetime
from zoneinfo import ZoneInfo

from openschedule import core
from openschedule.core.types import BusyWindow, Task, TimeRange

NYC = ZoneInfo("America/New_York")

tasks = (
    Task(id="piano", title="Piano warmup", category="Piano", desired_total_minutes=180),
    Task(id="design", title="Draft design doc", category="Spanish", estimated_minutes=120),
)
busy = (
    BusyWindow(
        start=datetime(2026, 5, 25, 13, tzinfo=NYC),
        end=datetime(2026, 5, 25, 14, tzinfo=NYC),
        title="1:1",
    ),
)
week = TimeRange(
    start=datetime(2026, 5, 25, tzinfo=NYC),
    end=datetime(2026, 6, 1, tzinfo=NYC),
)

policy = core.derive_policy(timezone="America/New_York", doctrine="deep_work")
windows = core.compute_availability_windows(busy, week, policy)
report = core.feasibility_report(tasks, windows, policy)

print("feasible:", report.feasible, "gap_minutes:", report.gap_minutes)
for slot in core.suggest_placements(tasks[0], windows, policy, limit=3):
    print(f"{slot.start} score={slot.score:.2f}")
```

Same code from the agent's perspective in an MCP-enabled harness:

```
Agent: list_tasks_in_notion("ENG-2026-Q2")
Agent: list_busy_windows_in_calendar("primary", week_start, week_end)
Agent: openschedule.derive_policy(timezone="America/New_York", doctrine="deep_work")
Agent: openschedule.compute_availability_windows(...)
Agent: openschedule.feasibility_report(...)
Agent: openschedule.suggest_placements(...)  # per task
Agent: openschedule.check_block(...)         # before committing each
Agent: openschedule.validate_plan(...)       # final pass
Agent: create_event_in_calendar(...)         # per block
Agent: create_page_in_notion(plan_summary)
```

OpenSchedule never touches your calendar or notes. **Bring your own MCP.**

## Architecture in one diagram

```
                 ┌────────────────────────────────────────────────┐
                 │                openschedule.core               │
                 │  pure functions · frozen pydantic v2 models    │
                 │  no I/O · no LLM · no clock reads              │
                 └────────────┬───────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              │               │               │
        ┌─────▼─────┐    ┌────▼────┐    ┌─────▼─────┐
        │   mcp/    │    │   api/  │    │   cli/    │
        │  stdio    │    │ FastAPI │    │  Typer    │
        └───────────┘    └─────────┘    └───────────┘
```

[`docs/architecture.md`](docs/architecture.md) covers the determinism invariants and the runbook for adding a primitive.

## Develop

```bash
uv sync --extra dev
uv run pytest                     # 205 tests
uv run ruff check                 # lint
uv run mypy                       # mypy --strict
uv run pre-commit install         # one-time
```

Each commit on `main` ships in a green state: tests pass, ruff clean, mypy strict clean. CI runs on Python 3.12 and 3.13 across Linux and macOS.

## License

MIT. See [`LICENSE`](LICENSE).

The legacy v1 implementation (LLM-wrapper scheduler with Google Calendar / Notion adapters) lives at git tag `v1`.
