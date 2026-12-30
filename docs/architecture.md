# Architecture

`base-harness` is a small set of reusable agent building blocks in vanilla LangGraph. It
is **model-agnostic**: it has its own message format, and the injected `ModelProvider` translates it at
the edge for Claude (the Anthropic API or Amazon Bedrock), OpenAI, DeepSeek or a local model.

Documents:
- `src/README.md`: the detailed guide to the whole system.
- `src/base_harness/README.md`: every package, its layer and what it owns.
- `docs/blueprint.md`: the design decisions and their reasons.
- `docs/contracts/`: the exact API of each package; the title of a page names its packages.

This file explains the mechanisms and the coding rules.

## 1. One run, end to end
1. A command loads two configs: the workflow's settings and the provider's.
2. `open_harness` (`composition/`) opens the shared collaborators and closes them at the end:
   logging, prompts, tools, skills, event sinks, the provider and the checkpointer.
3. The application's composition root constructs its agents with `harness.agent_dependencies`,
   and compiles its workflow with `harness.checkpointer`.
4. `harness.root_config(...)` starts a run: a thread, a new run identifier, the run's overrides
   and a new budget.
5. Each workflow node calls `agent.run(task, config)`, and stores the validated output.
6. `harness.metrics.finish_run(run_identifier)` returns what the run used.

## 2. The agent loop
One engine, `AgentLoop`, serves `ReactAgent`, `GatedReactAgent` and `SupervisorAgent`.
One invocation is one task, and it ends with one output validated by the agent's
Pydantic output model.

```
START → call_model → execute_tools ─┬─ output set ────────→ END
              ↑                     ├─ candidate set ─────→ gate ─┬─ approved → END
              └─────────────────────┴─ otherwise ─────────────────┴─ rejected → call_model
```

- **State.** `AgentState` has 6 fields: `messages` (append-only), `model_call_count`,
  `usage`, `candidate_output`, `gate_has_run` and `output`.
- **Self-healing.**
  - Invalid tool arguments, invalid `emit_output` arguments, unknown tools and
    recoverable tool errors become `is_error` tool results with readable feedback.
  - A reply without a tool call gets a reminder to call `emit_output`.
  - The one cap, `max_model_calls`, bounds every retry.
- **The gate** runs once per invocation. The verifier is **one single model call**: no
  tools, no loop. It gets the task, the transcript and the candidate, and answers with a
  `GateVerdict` through the provider's structured outputs. A
  rejection is sent back as feedback, and the next valid emit ends the run.
- **Supervisors** get one `delegate_to_<name>` tool per subagent. A subagent is a
  separate compiled graph with its own state: only the task goes in, and only its output
  JSON comes back. A recoverable subagent error becomes an error tool result; anything
  else propagates.
- **Workflows** embed agents with `agent_workflow_node`. Nested agents compile with
  `checkpointer=None`, so they use the parent's saver.

## 3. Configuration and the RunnableConfig cascade
- **Config is load-and-crash**: `yaml.safe_load`, then strict Pydantic JSON-mode
  validation of a frozen `HarnessSettings` model. Wrong input raises the raw
  `ValidationError`, `YAMLError`, `TypeError` (a YAML date, for example) or
  `FileNotFoundError`. Only `config/settings_loading.py` imports `yaml`.
- **Defaults** are written once, on the settings field. Values with no universally
  correct choice are required: model ids, the models a provider serves, the Bedrock region, prompt names and the
  checkpointer kind.
- **Credentials** never appear in settings. A key comes from the one environment variable the provider
  settings name; Bedrock's come from the AWS chain.
- **The cascade.** `build_root_runnable_config` puts `thread_id` and a frozen
  `RunContext` into `configurable`. The context holds the run id, the agent path, the
  `RunSettings` overrides and the run's `RunBudgetLedger`.
  - Every agent derives its child config with `child_runnable_config`, which uses
    `patch_config`: the same `thread_id`, the agent path plus its own name, and its own
    recursion limit.
  - Overrides and the budget therefore reach every agent and subagent at any depth.
  - No code mutates a config.

## 4. Model calls
`ModelClient.call` is the single wrapper, and knows no vendor. It:
1. checks that the provider serves the model at that effort (agents also check when they are built);
2. reserves the call in the run budget;
3. emits events;
4. calls `ModelProvider.complete`;
5. records usage and cost;
6. raises the catalogue error of a stop reason that is not an answer.

`ModelProvider.complete` is the only boundary with a vendor. It writes the request in the provider's
format, streams the reply through the vendor's SDK, reads it back into the library's format, and
translates SDK exceptions into catalogue errors. The SDK does the retries (`max_retries` in the
provider settings).
- **Two formats**: Anthropic Messages (Claude, Bedrock, local servers) and OpenAI Responses (OpenAI,
  DeepSeek).
- **The exact reply is kept** in each assistant message (`native_reply`). The same provider gets it
  back unchanged, reasoning included; another provider gets the message rebuilt from its blocks.
- **Prompt caching** on Claude is on by default, with one breakpoint on the system prompt, covering the
  tools and the system prompt, and one on the last message, which moves with the conversation. OpenAI
  and DeepSeek cache by themselves.
- Model ids are neutral (`claude-opus-5-5`) everywhere outside `providers/`. The provider file's model
  table maps each to its wire name, its price and the effort levels it accepts.

## 5. Observability
Emitters build frozen events, each carrying an `EventScope{thread_id, run_identifier,
agent_path}`, and pass them to one `EventDispatcher`. It fans each event out to:
- `TraceLoggingSink`: LangChain-style readable lines, indented by agent depth, at
  `silent`, `summary` or `full` verbosity;
- `MetricsRegistry`: process-level totals, plus per-run aggregates that
  are removed with `finish_run`. It covers tokens, cost, calls, failures, latency, tool
  results, structured-output rejections and gate verdicts;
- `JsonlEventSink`: one JSON object per event, for production analysis.

A failing sink is logged and never raised. `AgentRunStarted` carries the version labels of
every prompt the agent uses (trace, JSONL, metrics) and the git commit (JSONL). Both are also on
each `AgentResult`.

## 6. Prompts, versioning and skills
- **Templates** are `<name>.md.j2` files, with fragments in `fragments/`. They are
  rendered by Jinja with `StrictUndefined`. The application's directories are searched
  first, then the library defaults.
- **Versioning.** Each directory has `prompt_versions.json`, mapping `name → {version,
  fingerprint}`. The fingerprint covers the template and its includes.
  - `base-harness-prompts record DIR` plans against `HEAD`'s committed manifest.
  - `check DIR` is read-only and runs in the pre-commit hook.
  - The committed manifest ties each version to its commit.
  - At run time each label is `name@v3#<fingerprint>`, plus `+dirty` on a mismatch.
- **Skills** are `<dir>/<name>/SKILL.md` files (frontmatter plus body). Selected skills
  are listed in the system prompt, and the bound `load_skill` tool returns a skill's
  body (progressive disclosure).

## 7. Errors
Every library error is a `HarnessError` with a stable `error_code` from `ErrorCode`, a
message, a hint and details. `ERROR_CATALOGUE` maps every code to its class (26 codes).
`recoverable_by_model` decides between an error tool result and propagation.
`render()` gives the terminal message the CLIs print.

## 8. Testing
- **Fake model server.** `base_harness.testing.FakeModelServer` is a stdlib HTTP
  server.
  - It speaks four wire surfaces: the Anthropic API, Bedrock Mantle, bedrock-runtime with AWS
    eventstream, and OpenAI Responses.
  - The real SDKs run against it, driven by scripted or routed policies.
  - It records a journal and rejects the protocol mistakes our loop could make (roles,
    tool pairing, cache markers, forced tool choice, sampling parameters, reasoning sent back
    without its content).
  - One recorded run per surface pins every request, byte for byte.
- **Safety net.** The root `conftest.py` applies `applied_fake_credentials()`. No normal
  test can reach a real host.
- **Levels.**
  - Unit tests check each contract clause.
  - Integration tests run real graphs, tools, prompts and SQLite against the fake server.
  - CLI tests use `CliRunner`.
  - Architecture tests check the import layers, the docstrings and the 200-line limit.
- **Lean.** One sharp test per behaviour, and no duplicate coverage.
- **Live tests** run only with the user's approval and a run budget.

## 9. Coding rules
1. The contract is the exact API. Change it in the same commit as the code; if it is
   missing or unclear, ask before you decide.
2. Every `.py` file starts with a long contract docstring: purpose, public names, inputs
   and outputs, errors, invariants, and what the file does not do.
3. Files have at most 200 lines, ideally fewer.
4. Use verbose names, no acronyms. External names keep their spelling (`thread_id`,
   API fields).
5. Write explicit, spread-out code: early returns, blank lines, and banner comments
   between sections.
6. Custom types: `NewType` ids, frozen dataclasses for internal values,
   `HarnessSettings`/`HarnessDataModel` at boundaries, `TypedDict` for LangGraph state
   and `Protocol` for injected collaborators.
7. Composition over inheritance. The only hierarchies are errors, Pydantic models and
   Protocols.
8. Raise only catalogue errors, with an actionable hint, for conditions the library
   detects. Let config and programming errors raise raw. Never swallow an exception.
9. No `print` outside command-line modules; use `logging`. Trace output goes through the trace sink.
10. Run `uv run python -m mypy` (strict) and `uv run ruff check`. Use
    `uv run python -m pytest`.
11. Never call a real provider. Never weaken the safety net. Never read, print or commit
    secrets.
