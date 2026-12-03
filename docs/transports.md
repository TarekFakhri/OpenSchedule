# Transports

MCP, REST, CLI, and the Python library all call the same `core/` and share the same pydantic JSON shapes, so a payload written for one works in the others. REST and the CLI serve the four public functions in [`primitives.md`](primitives.md) under the same names. MCP serves only `plan_schedule` and `validate_plan`, since every tool an agent sees costs it tokens on every call.

## MCP

### Local agents over stdio

```bash
claude mcp add openschedule -- \
    uvx --from "openschedule[mcp] @ git+https://github.com/TarekFakhri/OpenSchedule" openschedule-mcp
```

From a checkout, point any MCP host at `uv run openschedule-mcp`.

### Remote agents over HTTP

Agents such as [Poke](https://poke.com) connect by URL. The server speaks stateless streamable HTTP at `/mcp`:

```bash
uv run openschedule-mcp --transport http    # 127.0.0.1:8000
```

To reach it from Poke without hosting anything:

```bash
npx poke@latest tunnel http://localhost:8000/mcp -n OpenSchedule
```

Set `OPENSCHEDULE_API_KEY` to require `Authorization: Bearer <key>`. Binding beyond loopback without a key is refused. `/healthz` is always public.

### Hosting on Vercel

`pyproject.toml` points Vercel at `deploy/vercel_app.py`, which serves `openschedule.mcp.hosted:app` and refuses to start without a key. Choose the **Python** framework preset and the repository root as the root directory.

1. Import the repository at <https://vercel.com/new>.
2. Set `OPENSCHEDULE_API_KEY` (for example, `openssl rand -hex 32`) and deploy.
3. Connect Poke:

   ```bash
   npx poke@latest mcp add https://<project>.vercel.app/mcp -n OpenSchedule -k <key>
   ```

Each call writes one line to the deployment's logs, such as `plan_schedule doctrine=default tasks=5 busy=4 ... unplaced=0 valid=True ms=41`: counts, issue codes, and timing. Arguments are never logged, so task titles and calendar events stay out of the logs.

### Typical agent flow

1. Read tasks from the user and the calendar from their calendar MCP.
2. Call `plan_schedule` with `now`, other events as `busy`, and the agent's earlier blocks as `movable_blocks`.
3. Apply `changes` through the calendar MCP: create `added`, update each `moved` event to its new times, delete `removed`.
4. Relay each unplaced task's `suggested_fix` to the user.

OpenSchedule never touches the calendar itself.

## REST

```bash
uv run openschedule-api    # 127.0.0.1:8000
curl -s http://127.0.0.1:8000/v1/list_doctrines | jq
```

`GET /v1/list_doctrines`, `POST /v1/describe_doctrine`, `POST /v1/plan_schedule`, `POST /v1/validate_plan`, and `GET /healthz`. Responses carry an `x-request-id` header. The same `OPENSCHEDULE_API_KEY` rules apply:

```bash
OPENSCHEDULE_API_KEY=... uv run openschedule-api --host 0.0.0.0
```

## CLI

Each subcommand reads JSON from `--input` or stdin and writes JSON to stdout. `describe-doctrine --rich` renders a doctrine for humans.

```bash
uv run openschedule list-doctrines
uv run openschedule describe-doctrine pomodoro --rich
jq -s add examples/*.json | uv run openschedule plan-schedule
```

## Python

```bash
uv add "openschedule @ git+https://github.com/TarekFakhri/OpenSchedule"
```

The base package depends only on pydantic. The `mcp`, `api`, and `cli` extras add each transport; `all` adds all three.
