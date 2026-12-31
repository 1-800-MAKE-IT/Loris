# loris

A slow, careful and lean agent for the terminal, for code first and other work too, with the core
features of Claude Code: subagents that are always checked, approvals, stored chats and a live trace of
every step. It runs on Claude, OpenAI, DeepSeek or a model on your own computer. It is a fork of
[`base_harness`](https://github.com/1-800-MAKE-IT/base_harness), and the base that later research
harnesses are compared with.

**Status:** built and tested. It has fixed a small bug and renamed a setting across eight files with a local Qwen4; the benchmark has not run on a
real Docker yet. [The plan](docs/loris-plan.md) lists the build order and what is next.

## Use it

It needs [uv](https://docs.astral.sh/uv/) and git (on Windows, Git for Windows, whose bash it uses).

```
uv sync --locked
copy .env.example .env      # then fill in your provider's key; git ignores .env

cd <your project>
uv run --project <this folder> --env-file <this folder>/.env python -m loris chat
```

It asks which model to use, Claude or a local one among them. Write the `--env-file` path with forward
slashes, on Windows too: uv drops backslashes from it. The agent works in the folder you start it from.

[`agent/README.md`](agent/README.md) explains the chat, its commands, approvals and settings.

## What is where

```
src/base_harness/      the library: agents, tools, prompts, providers, budgets (src/README.md)
agent/                 the agent itself (agent/README.md)
evals/                 the benchmark: SWE-bench Verified (evals/README.md)
docs/                  the plan, the library's design and its contracts
tests/, */tests/       offline tests: they never reach a real provider
```

## Work on it

```
uv sync --locked
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
```

Read [`CLAUDE.md`](CLAUDE.md) before changing anything.
