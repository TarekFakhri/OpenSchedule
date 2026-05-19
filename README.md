# OpenSchedule

> Model-free scheduling primitives for agentic schedulers. **Under construction (v2 rewrite).**

The legacy v1 implementation is preserved at the `v1` git tag (`git checkout v1`).

The v2 rewrite turns OpenSchedule into a deterministic primitives library exposed via **MCP**, **REST**, and **CLI**. No LLM calls live inside this code; the agent in your harness does the planning. See `docs/architecture.md` once Stage 8 lands.
