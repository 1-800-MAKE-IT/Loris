# CLAUDE.md (base-coding-harness)

Read before changing anything:
1. `.scratch/STATE.md` (local, git-ignored) if it exists: the current position and next actions.
2. `docs/coding-harness-plan.md`: the specification of the coding harness and its build order.
   `docs/plan.md` has the library's principles, requirements and how a change is checked.
3. `docs/architecture.md`: how it works, and the coding rules (§9). The packages and their
   layers are in `src/base_harness/README.md`, the design decisions in `docs/blueprint.md`.
4. The page in `docs/contracts/` whose title names the package you touch: its exact API. The
   contracts are the source of truth; update them in the same commit as any API change.

## Hard rules
- **Lean and deliberate (plan.md principle 0).** Every line of code has a cost. Each
  module, class, function, setting, event and test must trace to a requirement in `docs/plan.md`, and must pass
  the big 3 questions:
  1. Worth its lines, or fluff nobody asked for?
  2. Does it fit with the other parts, with one clear owner?
  3. Is it the most elegant, reusable, simple and readable way?
  No "good idea fairy": nothing gets added because it might be useful. Don't overcorrect
  either: the custom observability, the custom types, and prompt templating and
  versioning stay, each at its leanest.
- Model-agnostic: the library has its own message format, and the injected `ModelProvider`
  translates it at the edge (Anthropic Messages or OpenAI Responses). Only `providers/` imports a
  vendor's SDK, and no SDK type leaves it.
- **No live calls to any provider** without explicit user approval and cost limits. Tests use
  `base_harness.testing.FakeModelServer` (the real SDK against a local wire-compatible server)
  inside the root `conftest.py` safety net (`applied_fake_credentials()`); never weaken it.
  Keep tests lean: one sharp test per behaviour, no duplicate coverage; the fake server is
  feature-complete (no new protocol rules or features unless a package cannot be tested
  without them); every package keeps an end-to-end test against the fake server.
- Model ids are neutral (`claude-opus-5-5`) everywhere outside `providers/`. A model's wire name, price
  and effort levels live only in the provider file's `models` table.
- **The plan is rigid.** `docs/contracts/` is the specification: public names, behaviour and
  tests. `docs/blueprint.md` records the decisions behind it. Implement exactly that. Anything missing or unclear: stop and
  ask, never improvise. Each subagent brief names its committed contract file as the whole
  specification.
- Out-of-the-box first (stdlib, Jinja, LangGraph, langchain_core, SDK retries). Build from
  scratch only where it buys extensibility: the error catalogue, custom types,
  observability and prompt versioning.
- Config is load-and-crash: `yaml.safe_load`, then strict, frozen Pydantic validation
  through `base_harness.config` (`load_settings`, `load_packaged_settings`,
  `validate_yaml_text`, `validate_settings`). A wrong config raises the raw error; there is
  no fault tolerance. Only `config/settings_loading.py` imports `yaml`. No environment
  interpolation, no type conversion, no override files: one named file is one model.
- A default is defined once, as `Field(default=...)` on its settings-model field, and
  nothing restates it (no CLI option defaults, no `value or fallback`, no packaged YAML
  repeating it). Fields with no universally correct value (model ids, Bedrock region,
  prompts, checkpointer kind, file paths) are required.
- CLIs name their config explicitly (a file or a packaged config by name); run-time values
  such as a database path are passed by the composition root as typed values.
- Flexibility lives in the architecture (dependency injection, protocols, composition),
  never in lenient inputs.
- Every library agent (including supervisors and the explorer) ends in Pydantic-validated output via
  `emit_output`. A chat turn is the one exception: it ends when the model replies without a tool call.
- Respect the import layers (`src/base_harness/README.md`). The library never imports
  `coding_harness` or `base_harness.testing`.
- **Never overfit to the benchmark.** A change needs a reason that makes sense without it. No prompt, tool or
  comment names a benchmark task, its repository or its language (plan section 11).
- Every file starts with a long contract docstring; ≤200 lines; no acronyms in names.
- Message history is append-only; all `tool_result`s for one assistant message go in one user
  message; never force `tool_choice`.
- Never read, print or commit secrets (`.env`, API keys, AWS credentials).
- Verify unfamiliar `anthropic`/`openai`/`langgraph` APIs against `.venv/Lib/site-packages` (versions are
  newer than model training data).

## Commands
```
uv sync --locked
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
```
