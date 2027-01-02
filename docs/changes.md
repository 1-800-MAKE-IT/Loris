# Changes made while measuring

Each round of the improvement loop ([loris-plan.md](loris-plan.md), section 11): what was seen, what was changed and why
it makes sense without the benchmark, and what came of it. All runs use the local `qwen4-35b`, which costs nothing.

## Baseline, commit `c6a49e8`

| Set | Passed | Note |
|---|---|---|
| Scored | 7 of 10 | Counted only. Nobody has read these conversations. |
| Development | 3 of 6 | Read in full below. |

One scored task passed although it had used up its 200 model calls. One lasted 23 hours because the laptop lost power
and slept; nothing was lost.

**The three development failures are not faults of Loris.** Two hidden tests import a name that their issue never
mentions, so they fail to load unless the change happens to add it. The third wants one internal format for the entries,
which its issue does not mention either. Nothing was changed for them.

## Round 1: lead, and do not invent

**Seen in the development conversations**

- Notes were kept in 6 of 6 tasks, but the explorer was used in 3, a worker in 3, and both in none. The main agent ran
  28 to 108 commands itself in each task, and its conversation had to be summarised in 5 of the 6.
- In one task it made up an issue number, told the worker to write it in the changelog, and did not mention it. The gate
  could not see this: the worker had done what it was told.

**Changed, in the prompts only**

- `planning.md.j2`: the main agent leads, and subagents do the searching and the changing. The explorer is its first
  call, unless there are notes to read, and a worker makes every change, small ones too. Before, the prompt asked it to
  delegate but never said "instead of doing it yourself".
- `working_rules.md.j2`: the rule to state only what was seen now names files too, and says to leave out a number, name
  or link that is not known. `subagents.md.j2` asks for what the main agent knows "for sure".
- To stay under the prompt's size limit, sentences in `working_rules.md.j2`, `context.md.j2`, `planning.md.j2` and
  `tool_guidance.md.j2` got shorter.

**Why, without the benchmark:** delegating every task that is not trivial is a requirement of Loris, because its context
is short. An invented fact in a file is worse than a missing one.

**Result so far:** on the practice task, the first wording (commit `2251cdb`) made the explorer the first call and sent
three workers; the run before had one worker and no explorer. It passed both times, and took 45 minutes instead of 20.
It still made one source edit itself. The development set is still to be run.
