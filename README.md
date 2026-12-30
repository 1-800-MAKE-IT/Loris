# base-coding-harness

A lean terminal coding agent with the core features of Claude Code. It is a fork of
[`base_harness`](https://github.com/1-800-MAKE-IT/base_harness), and the base that later research
harnesses are compared with.

**Status: being built.** [`docs/coding-harness-plan.md`](docs/coding-harness-plan.md) is the
specification and lists the build order.

```
src/base_harness/     the library: agents, tools, prompts, providers, budgets (src/README.md)
coding/               the coding harness
docs/                 the plan, the library's design and its contracts
tests/, coding/tests/ offline tests: they never reach a real provider
```

## Work on it

```
uv sync --locked
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
```

Read [`CLAUDE.md`](CLAUDE.md) before changing anything. Keys live in a git-ignored `.env`;
`.env.example` lists the variable names.
