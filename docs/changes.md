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
mentions, so they cannot load whatever the change is. The third wants one internal format, while the pages that the
issue asks for do link correctly. Nothing was changed for them.

## Round 1: lead, and do not invent

**Seen in the development conversations**

- Notes were kept in 6 of 6 tasks, but the explorer was used in 3, a worker in 3, and both in none. The main agent ran
  28 to 108 commands itself in each task, and its conversation had to be summarised in 5 of the 6.
- In one task it made up an issue number, told the worker to write it in the changelog, and did not mention it. The gate
  could not see this: the worker had done what it was told.

**Changed, in the prompts only**

- `planning.md.j2`: the main agent leads, and subagents do the searching and the changing. The explorer is its first
  call, and a worker makes every change, small ones too. Before, the prompt asked it to delegate but never said "instead
  of doing it yourself".
- `working_rules.md.j2`: the rule to state only what was seen now names files and the tasks given to subagents, and says
  to leave out a number, name or link that is not known.
- To stay under the prompt's size limit, a sentence on following the project's style went from `working_rules.md.j2`
  (`coding_style.md.j2` says it too), and sentences
  in `context.md.j2`, `planning.md.j2` and `tool_guidance.md.j2` got shorter.

**Why, without the benchmark:** delegating every task that is not trivial is a requirement of Loris, because its context
is short. An invented fact in a file is worse than a missing one.

**Result:** not measured yet.
