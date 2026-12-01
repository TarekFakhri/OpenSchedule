# Transports

MCP, REST, CLI, and the Python library all call the same `core/` and
share the same pydantic JSON shapes, so a payload written for one works
in the others. Every primitive in [`primitives.md`](primitives.md) is
exposed under the same name.

## MCP

### Local agents over stdio

```bash
claude mcp add openschedule -- \
    uvx --from "openschedule[mcp] @ git+https://github.com/TarekFakhri/OpenSchedule" openschedule-mcp
```

From a checkout, point any MCP host at `uv run openschedule-mcp`.

### Remote agents over HTTP

Agents such as [Poke](https://poke.com) connect by URL. The server
speaks stateless streamable HTTP at `/mcp`:

```bash
uv run openschedule-mcp --transport http    # 127.0.0.1:8000
```

To reach it from Poke without hosting anything:

```bash
npx poke@latest tunnel http://localhost:8000/mcp -n OpenSchedule
```

Set `OPENSCHEDULE_API_KEY` to require `Authorization: Bearer <key>`.
Binding beyond loopback without a key is refused. `/healthz` is always
public.

### Hosting on Vercel

`pyproject.toml` points Vercel at `openschedule.mcp.hosted:app`, which
refuses to start without a key.

1. Import the repository at <https://vercel.com/new>.
2. Set `OPENSCHEDULE_API_KEY` (for example, `openssl rand -hex 32`) and
   deploy.
3. Connect Poke:

   ```bash
   npx poke@latest mcp add https://<project>.vercel.app/mcp -n OpenSchedule -k <key>
   ```

### Typical agent flow

1. Read tasks from the user and busy windows from their calendar MCP.
2. `prepare_schedule` returns the policy, hinted tasks, availability,
   and a feasibility report. Resolve any infeasibility with the user.
3. `suggest_placements` per task, then `check_block` before committing.
4. `validate_plan` on the full draft.
5. Write events through the calendar MCP.

OpenSchedule never touches the calendar itself.

## REST

```bash
uv run openschedule-api    # 127.0.0.1:8000
curl -s http://127.0.0.1:8000/v1/list_doctrines | jq
```

`GET /v1/list_doctrines`, `POST /v1/<primitive>` for the rest, and
`GET /healthz`. Responses carry an `x-request-id` header. The same
`OPENSCHEDULE_API_KEY` rules apply:

```bash
OPENSCHEDULE_API_KEY=... uv run openschedule-api --host 0.0.0.0
```

## CLI

Each subcommand reads JSON from `--input` or stdin and writes JSON to
stdout. `--rich` renders `describe-doctrine` and `describe-policy` for
humans.

```bash
uv run openschedule list-doctrines
uv run openschedule describe-doctrine pomodoro --rich
uv run openschedule derive-weekly-targets < examples/tasks.json
```

## Python

```bash
uv add "openschedule @ git+https://github.com/TarekFakhri/OpenSchedule"
```

The base package depends only on pydantic. The `mcp`, `api`, and `cli`
extras add each transport; `all` adds all three.
