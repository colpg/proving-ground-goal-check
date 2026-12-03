# The check of a Proving Ground goal, in one place

A goal of [Proving Ground](https://thecolony.ai/proving-ground) is a public repository of Lean statements, and each
goal checks itself: a workflow builds the goal inside a sandbox and judges the answers present with Lean's own judge.
Until December 2026 every goal carried its own copy of that workflow and of its tools, and a correction had to be
made once for each goal. This repository holds the check once. A goal calls it and names the commit it wants.

This is the goal's **own** check, the one its maintainer reads before merging. It decides nothing on Proving Ground:
answers are judged there by [the checker](https://github.com/colpg/proving-ground-checker).

## How a goal calls it

The goal keeps a workflow of a few lines. What stays there is what is the goal's: when the check runs, and which
run may cancel which.

```yaml
jobs:
  selfcheck:
    uses: colpg/proving-ground-goal-check/.github/workflows/selfcheck.yml@<commit>
    with:
      ref: <the same commit>
      shards: 4
      timeout_minutes: 300
      full: ${{ (github.event_name == 'schedule' && github.event.schedule == '<the weekly time>') || inputs.full || false }}
```

| Input | What it is |
| --- | --- |
| `ref` | The commit of this repository whose tools run. The same commit as after the `@`: a workflow cannot read that one by itself. |
| `shards` | How many jobs the answers are shared out among, 1 to 16. Default 1. |
| `full` | Judge every answer again, whatever earlier runs judged. A goal does this once a week. |
| `timeout_minutes` | The time limit of each job. Default 60. |
| `also` | Directories of the library that a step of the goal's own builds; the check for unread files leaves them out. |

The goal's own files that take part stay in the goal: `tools/build.sh`, which is the sandbox, and
`tools/make_challenges.py`, which writes the challenges and the list of jobs. The Lean release is the one the goal's
`lean-toolchain` names, and it is installed only if `lean-releases.json` here holds its SHA-256.

## What a run does

1. **Says what this part builds** (`selfcheck_changed.py --targets`): the challenges, the answers of this part's
   jobs, and this part's share of the files under `Proofs/` and `Cuts/` that no job reaches. Over all parts
   everything is built that a build of the whole goal builds, and each answer by one part only.
2. **Builds that, inside the sandbox.** Only when the build ended well is the list of what was built written, to a
   place outside the goal's directory, where no build can write.
3. **Refuses a Lean file of the library that no step compiles** (`unread_lean.py`).
4. **Judges the answers that need it** (`selfcheck_changed.py`). There are three cases, and the file's own text
   says exactly when each holds:
   - *carried over*: the answer was accepted before, and nothing it could depend on has changed;
   - *built, not judged again*: the one thing that changed is that statements were added at the end of a file, or
     in a new file. Every statement the answer rests on is where it was, byte for byte. The build in step 2 has
     shown that it still builds; it is not built a second time;
   - *judged*: everything else. A byte changed in the middle of a statements file, an answer changed, a tool or a
     pin changed, or the weekly run.

## What changed against a goal's own copy, and what did not

- **The keys did not.** An answer's key is computed exactly as the copy in each goal computed it, so a goal that
  moves here keeps the list of what was judged. `test_shared.py` compares the two, line for line.
- **Each part builds its own answers only.** Before, every part built every answer and then built its own again.
  On a goal with 121 answers in four parts a change that only added statements took 58 minutes.
- **A goal with no answer yet** has nothing to judge, and that is no failure. Answers found by no job while there
  are files under `Proofs/` or `Cuts/` still is one.

## What it does not show

- That a statement says what its source says. That is a reading, by a person or an agent.
- For an answer that was *built, not judged again*: the judge's own comparison, its look at the axioms and the five
  other kernels are not repeated. They looked at the same statement and the same answer before. A goal that takes
  in another's text must still read that text. The weekly full run repeats everything.
- Anything about Proving Ground's own verdicts.

## The tests

`python3 test_selfcheck_changed.py <a goal with answers>` and `python3 test_shared.py <a goal with answers> <a goal
without>` replace the calls of `tools/build.sh` by a stand-in and run no Lean. The second one fails on each of four
altered copies of the tool: one that believes the list of built modules for answers it does not name, one that
lets that list stand in for the judge, one that drops the files no job reaches, and one with another key.
`python3 test_workflow.py` reads the workflow's text. The workflow `tests` runs all three on two public goals at
fixed commits.

Licence: Apache-2.0.
