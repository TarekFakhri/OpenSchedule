# Examples

Realistic JSON inputs you can pipe through any transport. The examples
assume you're running from a checkout with `uv` installed.

## Discover doctrines

```bash
uv run openschedule list-doctrines | jq
uv run openschedule describe-doctrine deep_work --rich
```

## Derive a policy from overrides

```bash
cat examples/policy_overrides.json \
    | uv run openschedule derive-policy \
    | jq
```

## Aggregate weekly targets from tasks

```bash
cat examples/tasks.json \
    | uv run openschedule derive-weekly-targets \
    | jq
```

## Compute availability for the example week

```bash
# combine the busy list, range, and policy into the request shape
jq -n --slurpfile busy examples/busy.json --slurpfile policy <(
    cat examples/policy_overrides.json | uv run openschedule derive-policy
) '{busy: $busy[0].busy, range: $busy[0].range, policy: $policy[0]}' \
    | uv run openschedule compute-availability-windows \
    | jq
```

## End-to-end go/no-go check

```bash
# 1) policy
cat examples/policy_overrides.json | uv run openschedule derive-policy > /tmp/policy.json

# 2) availability
jq -n --slurpfile busy examples/busy.json --slurpfile policy /tmp/policy.json \
    '{busy: $busy[0].busy, range: $busy[0].range, policy: $policy[0]}' \
    | uv run openschedule compute-availability-windows > /tmp/availability.json

# 3) feasibility
jq -n \
    --slurpfile tasks examples/tasks.json \
    --slurpfile availability /tmp/availability.json \
    --slurpfile policy /tmp/policy.json \
    '{tasks: $tasks[0].tasks, availability: $availability[0], policy: $policy[0]}' \
    | uv run openschedule feasibility-report \
    | jq
```

## Same examples via the REST API

```bash
uv run python -m openschedule.api &
sleep 1

curl -s -X POST http://127.0.0.1:8000/v1/derive_policy \
    -H 'Content-Type: application/json' \
    -d @examples/policy_overrides.json | jq

curl -s -X POST http://127.0.0.1:8000/v1/derive_weekly_targets \
    -H 'Content-Type: application/json' \
    -d @examples/tasks.json | jq
```

## Same examples from Python

```python
import json
from pathlib import Path
from openschedule import core
from openschedule.api.schemas import (
    DerivePolicyRequest,
    DeriveWeeklyTargetsRequest,
    FeasibilityReportRequest,
)

policy_request = DerivePolicyRequest.model_validate_json(
    Path("examples/policy_overrides.json").read_text()
)
policy = core.derive_policy(
    timezone=policy_request.timezone,
    doctrine=policy_request.doctrine,
    overrides=policy_request.overrides,
)

tasks_request = DeriveWeeklyTargetsRequest.model_validate_json(
    Path("examples/tasks.json").read_text()
)
targets = core.derive_weekly_targets(tasks_request.tasks)
print(targets)
```
