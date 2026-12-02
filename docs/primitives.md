# Primitives

`plan_schedule`, `validate_plan`, `list_doctrines`, and `describe_doctrine` are the public API. REST and the CLI serve all four under the same names, and MCP serves the first two. The signatures below are the Python form; the JSON shapes use the same field names.

Switch on the `code` field of every issue and infeasibility reason. Never parse strings.

---

## `plan_schedule(tasks, busy, range, timezone, doctrine="default", overrides=None, fixed_blocks=(), movable_blocks=(), now=None) -> ScheduleResult`

Place every task and return `{changes, unplaced, feasibility, validation}`. Tasks go in dependency order, earliest deadline first, then by priority; each block takes the best `suggest_placements` slot, with ties going to the lightest day. Repeated tasks spread across days when there is room; set `separate_days` on a task whose sessions must never share a day.

Describe the calendar as it is: `busy` for other commitments, `fixed_blocks` for task blocks that must stay, and `movable_blocks` for an earlier plan's blocks. A movable block stays put while it still fits and is still needed; otherwise its time is placed again. Nothing new starts before `now`, and blocks already under way are kept. The same call plans a fresh week or fixes tonight.

`changes` says what to do to the calendar: create `added`, update each `moved` block's event to its new times, delete the `removed` ids, and leave the `kept` ids alone. A moved block keeps the id it had, so the calendar event it maps to keeps its identity.

`UnplacedTask` carries `task_id`, `scheduled_minutes`, `requested_minutes`, a `suggested_fix`, and a `reason`:

| reason | when |
|---|---|
| `no_slot` | no remaining slot satisfies the task's constraints |
| `prereq_unplaced` | a task it depends on didn't fit |
| `dependency_cycle` | its `depends_on` chain loops |

---

## `validate_plan(plan, tasks, busy, timezone, doctrine="default", overrides=None) -> ValidationResult`

Full-plan validation. **Never raises**; every constraint surfaces as a structured `ValidationIssue`. It takes the same `timezone`, `doctrine`, and `overrides` as `plan_schedule` and applies the same session hints, so a plan from `plan_schedule` validates exactly as it did there. `validate_with_policy(plan, busy, policy, tasks)` does the same check against a policy you already resolved.

`ValidationIssue` codes (discriminated on `code`):

| code | severity | when |
|---|---|---|
| `overlap` | error | two blocks overlap |
| `busy_conflict` | error | a block overlaps a busy window |
| `unavailable_conflict` | error | a block overlaps the policy's `unavailable` hours |
| `before_day_start` | error | a block starts before the policy's `day_start` |
| `bedtime_violation` | error | a block ends after the policy's bedtime |
| `short_break` | warn | gap between blocks under `min_break_minutes` |
| `oversized_block` | warn | a block exceeds the task or session-hint max |
| `weekend_cap` | warn | weekend work exceeds `max_weekend_minutes_per_day` |
| `weekly_target_exceeded` | warn | category scheduled exceeds its target |
| `unknown_category` | warn | block category not referenced by tasks/hints/targets |
| `task_uncovered` | info | task with `desired_*` minutes not fully scheduled |
| `deadline_missed` | error | a block ends after its task's deadline |
| `prereq_violation` | error | a block starts before a prereq task's last block ends, or a prereq has no scheduled block |
| `same_day` | error | two sessions of a `separate_days` task share a day |

`ValidationResult.valid` is true iff no issue has severity `error`. `coverage` is one `TaskCoverage` per task (`scheduled_minutes`, `requested_minutes`, `fully_covered`).

---

## `list_doctrines() -> tuple[DoctrineSummary, ...]`

Enumerate the available scheduling doctrines.

**Returns:** tuple of `{name, description, one_liner}`.

```python
from openschedule import core
for summary in core.list_doctrines():
    print(summary.name, "-", summary.one_liner)
```

---

## `describe_doctrine(name) -> Doctrine`

Return the full Doctrine record for a name.

**Inputs:**
- `name: DoctrineName`: one of `default`, `pomodoro`, `ultradian`, `deep_work`, `buffered`.

**Raises:** `UnknownDoctrineError` if the name is unknown.

---

## Building blocks

The steps `plan_schedule` is made of, importable from `openschedule.core` for Python callers who want one on its own. They are not served over MCP, REST, or the CLI.

### `prepare_schedule(tasks, busy, range, timezone, doctrine="default", overrides=None) -> ScheduleContext`

Run `derive_policy`, `apply_session_hints`, `compute_availability_windows`, and `feasibility_report` in one call. Returns `{policy, tasks, availability, feasibility}`, identical to calling each primitive in turn. The usual first call for a remote agent.

### `derive_policy(timezone, doctrine="default", overrides=None, range=None) -> Policy`

Project a doctrine plus optional sparse overrides into a Policy.

- Scalars on `overrides` replace the doctrine value.
- `unavailable`, `session_hints` and `weekly_targets` replace wholesale with no element-level deep merge.
- `unavailable` lists hours that recur each week, such as work, when nothing may be scheduled: `{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "17:00", "label": "work"}`. They are read in the policy's timezone, so they follow daylight saving time.
- `weekly_targets` are NOT auto-derived. Pass them in via `overrides` if you've called `derive_weekly_targets` separately.

### `apply_session_hints(tasks, doctrine="default") -> tuple[Task, ...]`

Fill in `min_block_minutes`, `max_block_minutes`, `splittable`, `desired_occurrences`, `estimated_minutes`, and `preference` from the doctrine when the task didn't set them. Idempotent: calling twice with the same doctrine returns the same tasks.

### `compute_availability_windows(busy, range, policy) -> tuple[AvailabilityWindow, ...]`

Return free intervals inside `range` that don't overlap any `busy` window, within each day's `day_start` to `bedtime`. Each window is annotated:

| field | meaning |
|---|---|
| `id` | stable id (`win_0000`, `win_0001`, …) |
| `start`, `end`, `duration_minutes` | the interval itself |
| `weekday`, `is_weekend` | day-of-week classification |
| `time_of_day` | classification at `start` (one of early_morning, morning, afternoon, evening, night) |
| `crosses_time_of_day` | additional bands the window touches |
| `preceded_by_busy` | True if a busy window ends within `policy.min_break_minutes` before `start` |
| `succeeded_by_busy` | symmetric, after `end` |
| `fits_min_block_for` | category names from `policy.session_hints` whose `min_block_minutes` fits |
| `suggested_split_minutes` | set when the window exceeds `policy.max_consecutive_focus_minutes` |

### `feasibility_report(tasks, availability, policy) -> FeasibilityReport`

Up-front go/no-go report on whether the task list fits in the availability under the policy.

**Returns:** `{requested_minutes, available_minutes, gap_minutes, feasible, per_task: tuple[TaskFeasibility], reasons: tuple[InfeasibilityReason]}`

`break_minutes` is the least break time any plan needs between blocks: a window holding several blocks needs `min_break_minutes + transition_buffer_minutes` between each pair. `gap_minutes` is `requested_minutes + break_minutes - available_minutes`, negative when there is room to spare.

`InfeasibilityReason` variants (discriminated on `code`):

| code | when |
|---|---|
| `insufficient_total_time` | requested minutes plus the breaks between blocks exceed the time available |
| `task_cannot_fit` | a specific task can't fit anywhere |
| `deadline_unreachable` | no eligible window ends before the deadline |
| `min_block_never_fits` | the largest window is shorter than the task's min_block |
| `over_weekly_target` | a category requests more than its weekly_target |

Every variant has a `suggested_fix: str` for the agent to display.

### `suggest_placements(task, availability, policy, current_plan=None, limit=10) -> tuple[RankedSlot, ...]`

Rank candidate slots for the next block of a task, best first. Blocks of the task already in `current_plan` count toward its request, so a fully placed task gets no slots. Slots are carved around planned blocks, keep `min_break_minutes + transition_buffer_minutes` from neighbors, honor the task's deadline, `earliest_start`, `latest_end`, prereqs, and maximum block size, and stay within the policy's weekend allowance. Each `RankedSlot` carries `score` ∈ [0, 1] and the `PlacementReason` codes that contributed.

`PlacementReason` codes:

- `matches_preferred_time_of_day`, `matches_preferred_weekday`
- `fits_preferred_block_size`, `preserves_min_break`
- `before_deadline`, `low_fragmentation`
- `deprioritized_due_to_misfit` (negative weight)

`window_id` correlates each slot back to the source `AvailabilityWindow`, so the agent can explain or override the ranking with confidence.

If `task.depends_on` is set and `current_plan` already contains blocks for those prereqs, suggest_placements filters out slots that would start before the latest prereq block ends. If a prereq has no block in the current plan, suggest_placements doesn't filter on it; `validate_plan` will catch the missing prereq later.

### `check_block(candidate, current_plan, busy, policy, tasks=(), availability=()) -> CheckResult`

Pre-flight check for a single candidate. Runs the same validators as `validate_plan` but scoped to issues that mention the candidate. When `tasks` and `availability` are supplied and the check fails, `suggested_alternatives` populates from `suggest_placements`.

### `derive_weekly_targets(tasks) -> tuple[WeeklyTarget, ...]`

Aggregate per-task minute requests into per-category weekly targets. A task contributes when it has either `desired_total_minutes` or both `desired_occurrences` and `estimated_minutes`. Tasks without a `category` produce no target. **Use this only when you want the agent to commit to category-level minute targets**; see `derive_policy`.

### `describe_policy(policy) -> PolicySummary`

Structured human-readable summary of a Policy. Use it to quote the policy back to the user, log it next to a plan, or pretty-print it via the CLI's `--rich` flag.
