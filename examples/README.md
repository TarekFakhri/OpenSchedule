# Examples

A sample week: tasks, calendar busy windows, and policy overrides. Run from a checkout with `uv` and `jq` installed.

## Discover doctrines

```bash
uv run openschedule list-doctrines | jq
uv run openschedule describe-doctrine deep_work --rich
```

## Prepare the week in one call

The three files merge into a `prepare_schedule` request:

```bash
jq -s add examples/tasks.json examples/busy.json examples/policy_overrides.json \
    | uv run openschedule prepare-schedule \
    | jq .feasibility
```

## Plan the week in one call

The same payload produces a complete plan:

```bash
jq -s add examples/tasks.json examples/busy.json examples/policy_overrides.json \
    | uv run openschedule plan-schedule \
    | jq '{valid: .validation.valid, unplaced, blocks: [.changes.added[] | {title, start, end}]}'
```

## Same request over REST

```bash
uv run openschedule-api &

jq -s add examples/tasks.json examples/busy.json examples/policy_overrides.json \
    | curl -s -X POST http://127.0.0.1:8000/v1/prepare_schedule \
        -H 'Content-Type: application/json' -d @- \
    | jq .feasibility
```

## Same request from Python

```python
import json
from pathlib import Path

from openschedule import core
from openschedule.api.schemas import PrepareScheduleRequest

payload = {}
for name in ("tasks", "busy", "policy_overrides"):
    payload |= json.loads(Path(f"examples/{name}.json").read_text())
req = PrepareScheduleRequest.model_validate(payload)

context = core.prepare_schedule(
    req.tasks, req.busy, req.range, req.timezone, doctrine=req.doctrine, overrides=req.overrides
)
print(context.feasibility)
```
