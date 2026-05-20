# Doctrines

A doctrine is a named bundle of default block sizes, breaks, and
weekend rules. The agent picks one (or the user does), and
`derive_policy` projects it into a `Policy` with optional overrides.

| Doctrine | min | preferred | max | break | focus cap | buffer | weekend |
|---|---:|---:|---:|---:|---:|---:|---|
| `default` | 30 | 60 | 90 | 10 | 120 | 5 | yes (4h cap) |
| `pomodoro` | 25 | 25 | 25 | 5 | 100 | 0 | yes |
| `ultradian` | 75 | 90 | 90 | 20 | 90 | 0 | yes |
| `deep_work` | 90 | 120 | 240 | 30 | 240 | 10 | no |
| `buffered` | 30 | 45 | 60 | 15 | 120 | 15 | yes (2h cap) |

All durations are minutes. "Buffer" is `transition_buffer_minutes` —
extra space the agent should leave around each block on top of the
break. "Focus cap" is `max_consecutive_focus_minutes` — windows longer
than this get a `suggested_split_minutes` annotation.

## When to pick which

- **`default`** — start here. Balanced for a generalist week.
- **`pomodoro`** — shallow execution work where consistency beats deep
  focus. Email batches, code review, repetitive tasks.
- **`ultradian`** — sustained focus tasks with predictable recovery.
  Aligned with the body's natural ultradian rhythm. Writing, design,
  research.
- **`deep_work`** — weeks dominated by cognitively demanding tasks.
  Long uninterrupted blocks, no weekend work.
- **`buffered`** — interrupt-heavy weeks. Each block ships with a
  15-minute transition buffer to prevent cascading delays.

## Composing with overrides

Doctrines are starting points. Sparse overrides on `derive_policy`
replace specific fields; lists replace wholesale.

```python
from openschedule import core
from openschedule.core.types import PolicyOverrides, WeeklyTarget

policy = core.derive_policy(
    timezone="America/New_York",
    doctrine="deep_work",
    overrides=PolicyOverrides(
        bedtime="23:00",
        weekly_targets=(
            WeeklyTarget(category="Piano", target_minutes=180, priority="must"),
        ),
        custom_notes="ramp up before the recital Thursday",
    ),
)
```

## Adding a doctrine

1. Add a new file under `src/openschedule/core/doctrines/`. It should
   export a single frozen `Doctrine` constant.
2. Register it in `src/openschedule/core/doctrines/__init__.py` and add
   the name to the `DoctrineName` `Literal` in `core/types.py`.
3. Document the numbers in this file.
4. Add a row to the matrix above.
