# Agents

**Job: run a model in a loop until it hands in an answer that fits a Pydantic model.** Everything
below this layer (models, tools, prompts, skills) exists so that this package can stay small.

Layer 5. Workflows use its classes; only `composition` sits above it.

## The agents

| Class | What it does | Use it when |
|---|---|---|
| `ReactAgent` | Calls tools until it submits its output | One job, one agent |
| `GatedReactAgent` | The same, then one reviewer call approves the output or sends it back once | A wrong answer is costly |
| `SupervisorAgent` | Delegates to subagents through tools | The work splits into parts with different tools or models |

A subagent can be any agent, a gated one included. All three classes wrap the same `AgentLoop`: a
gate is one more node, and a supervisor is one more kind of tool.

## The loop

```
START → call_model → execute_tools ─┬─ output accepted ──────→ END
              ↑                     ├─ output, gate to come → gate ─┬─ approved → END
              │                     └─ otherwise ─┐                 └─ rejected ─┐
              └───────────────────────────────────┴──────────────────────────────┘
```

A plain-text reply does not end the run. The model finishes by calling a tool named `emit_output`, whose
arguments are your output model. If they are valid, the run ends. If not, the model reads what was
wrong and tries again.

| The model does this | The loop answers |
|---|---|
| Calls a tool with wrong arguments | An error result that names each wrong field |
| Calls a tool that does not exist | An error result telling it to use the tools it has |
| Submits an output that does not fit | An error result that names each wrong field |
| Submits an output next to other calls, or twice | An error for the output; the other calls still run |
| Stops without submitting | A reminder to call `emit_output` |

Every one of these uses up a model call. At `max_model_calls` (20 by default) the run fails with
`AgentIterationLimitError`. A reply that was refused or cut off also fails the run. There is never a
partial output.

## The gate

The reviewer is **one model call**, not an agent: no tools and no loop. It reads the task, the
end of the transcript (`transcript_max_characters`, 40,000 by default) and the candidate output, and
returns `approved` and `feedback`. It runs once per task: after a rejection, the next valid output is
final and is not reviewed again.

## Supervisors and subagents

- Each subagent becomes a tool named `delegate_to_<name>`.
- The subagent sees only the task text it is given. The supervisor sees only the output it returns.
  Neither sees the other's conversation, and each delegation starts afresh.
- They share the run: the same thread, overrides and budget.
- If a subagent runs out of calls or its reply is cut off, the supervisor is told and can try a
  smaller task. Any other failure ends the run.

## What is in here

| File | What it holds |
|---|---|
| `react_agent.py`, `gated_react_agent.py`, `supervisor_agent.py` | The three public classes |
| `agent_loop.py` | The engine: builds tools, prompt and graph once, then runs tasks |
| `graph_builder.py` | The LangGraph nodes and edges drawn above |
| `model_node.py`, `tools_node.py`, `gate_node.py` | One node each |
| `gate_call.py` | `ask_verifier`: the one model call that judges finished work, for any graph with a gate |
| `agent_state.py` | What the graph remembers during one task |
| `agent_settings.py` | `AgentSettings` and `GateSettings`, the YAML of an agent |
| `emit_output.py`, `gate.py` | The output tool; the reviewer's verdict |
| `delegation_tool.py` | Turns a subagent into a tool |
| `transcript.py` | Writes the conversation as text for the reviewer |
| `agent_dependencies.py`, `loop_parts.py` | What an agent and its nodes are given |
| `agent_result.py`, `agent_protocol.py` | What a run returns; what counts as an agent |
| `workflow_node.py` | `agent_workflow_node`, which puts an agent in a LangGraph workflow |

## Add an agent to a workflow

1. Write its output as a `HarnessDataModel`. Its schema is what the model must fill in.
2. Add an `AgentSettings` field to the workflow's settings, and its values to the YAML:

   ```yaml
   sql_analyst:
     name: sql_analyst
     description: Answers one data question with read-only SQL on the sales database.
     model: {model_identifier: claude-haiku-5-5}
     system_prompt: sql_analyst_system
     tools: [{name: sqlite_query}]
     skills: [sql-style]
   ```

   This example is from [`graphs/`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/graphs) in `base_harness`, whose composition root gives `open_harness` its database path,
   prompt folder and skills folder.

3. Construct it in the composition root:

   ```python
   sql_analyst = ReactAgent(settings.sql_analyst, output_model=SqlFindings, dependencies=dependencies)
   analyst = SupervisorAgent(
       settings.analyst, subagents=[sql_analyst], output_model=Analysis, dependencies=dependencies
   )
   ```

   A `GatedReactAgent` takes a second settings object, `GateSettings`, for its one verifier call.
   The library ships both of its prompts:

   ```yaml
   sql_analyst_gate:
     model: {model_identifier: claude-sonnet-5-6}
     system_prompt: gate_verifier_system
     review_prompt: gate_review
   ```

4. Embed it in a graph with `agent_workflow_node`, or call `await agent.run(task, config)`
   with a config from `harness.root_config(...)`.

The agent type and its subagents are chosen in code, never in YAML. A `description` is read by
models: it goes into the agent's own prompt and into its supervisor's delegation tool.

## What a run returns

`AgentResult` holds the validated `output`, the same as JSON (`output_json`), the agent's own token
`usage` and call count, the versions of its prompts and your git commit. Totals for a whole run,
subagents included, come from the metrics.

Exact API: [`docs/contracts/agents.md`](../../../docs/contracts/agents.md).
