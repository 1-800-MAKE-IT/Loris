"""Integration: ``SupervisorAgent`` over a ``GatedReactAgent``, against ``FakeClaudeServer``.

Contract under test
-------------------
The brief's fourth agent type, end to end. The supervisor delegates twice, the subagent's
output passes its gate each time (once per invocation, not once per agent), and the
supervisor emits. The test checks the exact order of the run's events, each with the path of
the agent it belongs to, what they record, and that they all share one ``thread_id``.
"""

import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from base_harness.agents import (
    AgentDependencies,
    AgentSettings,
    GatedReactAgent,
    GateSettings,
    SupervisorAgent,
)
from base_harness.config import HarnessDataModel
from base_harness.models import ModelSettings
from base_harness.observability import (
    AgentRunFinished,
    AgentRunStarted,
    GateVerdictIssued,
    HarnessEvent,
)
from base_harness.runtime import RunBudgetSettings, RunSettings, build_root_runnable_config
from base_harness.testing import (
    FakeClaudeServer,
    RoutedPolicy,
    ScriptedPolicy,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.types import PromptName, ThreadId, TokenUsage

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]

GATE_SETTINGS = GateSettings(
    model=ModelSettings(model_identifier="claude-opus-5-5"),
    system_prompt=PromptName("gate_verifier_system"),
    review_prompt=PromptName("gate_review"),
)
SUPERVISOR = ("supervisor",)
RESEARCHER = ("supervisor", "researcher")

DELEGATION_EVENTS = [
    ("ModelCallStarted", SUPERVISOR),
    ("ModelCallCompleted", SUPERVISOR),
    ("ToolCallStarted", SUPERVISOR),
    ("AgentRunStarted", RESEARCHER),
    ("ModelCallStarted", RESEARCHER),
    ("ModelCallCompleted", RESEARCHER),
    ("StructuredOutputAccepted", RESEARCHER),
    ("ModelCallStarted", RESEARCHER),
    ("ModelCallCompleted", RESEARCHER),
    ("GateVerdictIssued", RESEARCHER),
    ("AgentRunFinished", RESEARCHER),
    ("ToolCallCompleted", SUPERVISOR),
]


class Answer(HarnessDataModel):
    total: int


async def test_a_gated_subagent_runs_inside_the_supervisor_with_ordered_events(
    open_agent_dependencies: DependenciesOpener,
    agent_settings: SettingsFactory,
    recorded_events: list[HarnessEvent],
) -> None:
    emit = {"total": 3}
    config = build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RunSettings(run_label="nightly", tags=("apples",)),
        budget_settings=RunBudgetSettings(),
        recursion_limit=100,
    )
    delegations = [
        tool_use_reply("delegate_to_researcher", {"task": task})
        for task in ("Count the apples.", "Count them again.")
    ]
    verdict = text_reply(json.dumps({"approved": True, "feedback": ""}))
    policy = RoutedPolicy(
        {
            "strict reviewer": ScriptedPolicy([verdict, verdict]),
            "You are researcher.": ScriptedPolicy([emit_output_reply(emit)] * 2),
            "You are supervisor.": ScriptedPolicy([*delegations, emit_output_reply(emit)]),
        }
    )

    with FakeClaudeServer(policy) as server:
        async with open_agent_dependencies(server) as dependencies:
            researcher = GatedReactAgent(
                agent_settings("researcher"),
                GATE_SETTINGS,
                output_model=Answer,
                dependencies=dependencies,
            )
            supervisor = SupervisorAgent(
                agent_settings("supervisor"),
                subagents=[researcher],
                output_model=Answer,
                dependencies=dependencies,
            )
            result = await supervisor.run("How many apples are there?", config)

    server.journal.assert_no_failures()
    assert result.output == Answer(total=3)
    assert {event.scope.thread_id for event in recorded_events} == {"thread-1"}
    assert [(type(event).__name__, event.scope.agent_path) for event in recorded_events] == [
        ("AgentRunStarted", SUPERVISOR),
        *DELEGATION_EVENTS,
        *DELEGATION_EVENTS,
        ("ModelCallStarted", SUPERVISOR),
        ("ModelCallCompleted", SUPERVISOR),
        ("StructuredOutputAccepted", SUPERVISOR),
        ("AgentRunFinished", SUPERVISOR),
    ]

    # ---- What the events record ----
    started = [event for event in recorded_events if isinstance(event, AgentRunStarted)]
    assert [event.agent_kind for event in started] == ["supervisor", "gated_react", "gated_react"]
    assert started[0].task_preview == "How many apples are there?"
    assert (started[0].run_label, started[0].run_tags) == ("nightly", ("apples",))
    verdicts = [event for event in recorded_events if isinstance(event, GateVerdictIssued)]
    assert [event.approved for event in verdicts] == [True, True]
    finished = recorded_events[-1]
    assert isinstance(finished, AgentRunFinished)
    assert (finished.outcome, finished.model_call_count) == ("succeeded", 3)
    assert finished.usage == TokenUsage(input_tokens=30, output_tokens=15)
