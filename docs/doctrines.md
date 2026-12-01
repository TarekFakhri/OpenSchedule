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

Every doctrine plans a waking day from `day_start` 08:00 to `bedtime`
00:00 (midnight); override either per user. All durations are minutes. **Buffer** is `transition_buffer_minutes`,
extra space to leave around each block on top of the break. **Focus
cap** is `max_consecutive_focus_minutes`; longer windows get a
`suggested_split_minutes` annotation.

## When to pick which

- **`default`**: balanced for a generalist week. Start here.
- **`pomodoro`**: shallow execution work where consistency beats depth,
  such as email, code review, and repetitive tasks.
- **`ultradian`**: sustained focus in 90-minute cycles with recovery
  breaks. Writing, design, research.
- **`deep_work`**: weeks dominated by demanding work. Long uninterrupted
  blocks and no weekend work.
- **`buffered`**: interrupt-heavy weeks. A 15-minute buffer around each
  block keeps delays from cascading.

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
            WeeklyTarget(category="Writing", target_minutes=240, priority="must"),
        ),
        custom_notes="Protect mornings for writing.",
    ),
)
```

## Adding a doctrine

1. Add a module under `src/openschedule/core/doctrines/` exporting one
   frozen `Doctrine` constant.
2. Register it in `core/doctrines/__init__.py` and add its name to the
   `DoctrineName` literal in `core/types.py`.
3. Add a row to the table above. `tests/test_docs.py` fails until the
   row matches the constant.
