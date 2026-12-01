# Transports

Three ways to call OpenSchedule. They share the same `core/` and the
same wire shapes (pydantic v2 JSON), so a fixture you write for one
works in all three.

## MCP (the primary transport)

Add the server to Claude Code:

```bash
claude mcp add openschedule -- uvx openschedule-mcp
```

Or, from a checkout:

```bash
claude mcp add openschedule -- uv run python -m openschedule.mcp
```

For Claude Cowork (or another MCP-aware agent), use whatever the host's
"add MCP server" command is — the executable to point at is
`uvx openschedule-mcp` once published, or
`uv run python -m openschedule.mcp` from source.

### Over HTTP

Remote agents such as [Poke](https://poke.com) connect by URL. Serve
stateless streamable HTTP at `/mcp`:

```bash
uv run openschedule-mcp --transport http          # 127.0.0.1:8000
```

Expose it to Poke without hosting anything:

```bash
npx poke@latest tunnel http://localhost:8000/mcp -n OpenSchedule
```

Set `OPENSCHEDULE_API_KEY` to require `Authorization: Bearer <key>`;
binding beyond loopback without one is refused. `/healthz` is always
public.

### Hosting on Vercel

The repo deploys to Vercel's free Hobby plan as-is; `pyproject.toml`
points Vercel at `openschedule.mcp.hosted:app`, which refuses to start
without a key.

1. Import the repository at <https://vercel.com/new>.
2. Add the environment variable `OPENSCHEDULE_API_KEY`, e.g. from
   `openssl rand -hex 32`, and deploy.
3. Connect Poke:

   ```bash
   npx poke@latest mcp add https://<project>.vercel.app/mcp -n OpenSchedule -k <key>
   ```

Inside an agent loop, every primitive appears as an MCP tool named
exactly like the Python functions:

```
openschedule.list_doctrines
openschedule.describe_doctrine
openschedule.derive_weekly_targets
openschedule.derive_policy
openschedule.apply_session_hints
openschedule.compute_availability_windows
openschedule.feasibility_report
openschedule.prepare_schedule
openschedule.suggest_placements
openschedule.check_block
openschedule.validate_plan
openschedule.describe_policy
```

The agent typically pairs OpenSchedule with a calendar MCP and a notes
MCP — bring your own. A sample conversation flow:

1. Agent calls `notion.query_database` → list of tasks (your data, your
   schema).
2. Agent calls `google_calendar.list_events` → busy windows.
3. Agent calls `openschedule.derive_policy` (and optionally
   `derive_weekly_targets`, `apply_session_hints`).
4. Agent calls `openschedule.compute_availability_windows`,
   `openschedule.feasibility_report`.
5. For each task, `openschedule.suggest_placements`; agent picks one and
   calls `openschedule.check_block` before committing.
6. Final pass: `openschedule.validate_plan` on the assembled plan.
7. Agent calls `google_calendar.create_event` per block, and writes a
   summary back via `notion.create_page`.

OpenSchedule never touches your calendar or notes. Bring your own MCP.

## REST API

```bash
uv run python -m openschedule.api    # binds 127.0.0.1:8000 by default
```

Then:

```bash
curl -s http://127.0.0.1:8000/v1/list_doctrines | jq
curl -s -X POST http://127.0.0.1:8000/v1/derive_policy \
    -H 'Content-Type: application/json' \
    -d '{"timezone": "America/New_York", "doctrine": "deep_work"}' \
    | jq
```

Routes: `GET /v1/list_doctrines`, `POST /v1/<every_other_primitive>`,
plus `GET /healthz`. Every response carries an `x-request-id` header.

Set `OPENSCHEDULE_API_KEY` to require `Authorization: Bearer <key>` on
every route except `/healthz`. Binding anything other than loopback
without a key is refused:

```bash
OPENSCHEDULE_API_KEY=... uv run python -m openschedule.api --host 0.0.0.0
```

## CLI

```bash
uv run openschedule --help
uv run openschedule list-doctrines
uv run openschedule describe-doctrine pomodoro --rich
```

Pipe JSON in, get JSON out:

```bash
cat examples/tasks.json \
    | uv run openschedule derive-weekly-targets \
    | jq
```

Each subcommand accepts either `--input file.json` or stdin. The
`--rich` flag renders a human-readable view for `describe-doctrine` and
`describe-policy`.

## Python library

```python
from openschedule import core

policy = core.derive_policy(timezone="America/New_York", doctrine="default")
windows = core.compute_availability_windows(busy=(), range=my_range, policy=policy)
report = core.feasibility_report(my_tasks, windows, policy)
```

`pip install openschedule` pulls only `pydantic`. Add the MCP, REST, or
CLI extras with `pip install 'openschedule[mcp]'`,
`pip install 'openschedule[api]'`, etc.
