# Docs

**Job: say what the system must be, why it is built this way, and exactly how each part behaves.**
The READMEs next to the code explain; the pages here decide. When the two differ, the contract is
right and the README needs fixing.

## What is in here

| Page | Answers | Read it when |
|---|---|---|
| `plan.md` | What must this system be, and how is a change checked? | Before you add or remove anything |
| `blueprint.md` | Why was it built this way? | You are about to question a design |
| `architecture.md` | How does it work, in brief, and what are the coding rules? | Before you write code |
| `contracts/` | What exactly does this package promise? | Before you touch that package |

For an explanation of the whole system, start with [`src/README.md`](../src/README.md) instead.

## The contracts

A contract gives a package's public names, its behaviour, its errors and what its tests prove. It is
the specification: it changes in the same commit as the code.

| Contract | Covers |
|---|---|
| [`agents.md`](contracts/agents.md) | `agents`, `composition`, the library's prompt templates |
| [`core.md`](contracts/core.md) | `errors`, `types`, `config` |
| [`runtime.md`](contracts/runtime.md) | `runtime`, `checkpointing` |
| [`models.md`](contracts/models.md) | `models` |
| [`providers.md`](contracts/providers.md) | `providers` |
| [`prompts.md`](contracts/prompts.md) | `prompts`, `skills` |
| [`tools.md`](contracts/tools.md) | `tools`, `tool_library` |
| [`observability.md`](contracts/observability.md) | `observability` |
| [`testing.md`](contracts/testing.md) | `testing` and the safety net |
| [`graphs.md`](contracts/graphs.md) | The example workflow |
| [`evals.md`](contracts/evals.md) | The eval command |

## Which page do I change?

| You changed | Update |
|---|---|
| A public name, a behaviour or an error | Its contract, and the package README if the explanation is now wrong |
| A mechanism or a coding rule | `architecture.md` |
| A design decision | `blueprint.md` |
| A requirement | `plan.md`, and only with the owner's agreement |
