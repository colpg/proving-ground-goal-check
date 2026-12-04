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
| `ledger` | Take from Proving Ground's public ledger which answers its judge accepted, so that they are not judged a second time here. Default true. |
| `mathlib` | The goal depends on Mathlib: it is fetched at the revision the goal pins, with its build cache, before anything of the goal is built. Default false. |

The goal's own files that take part stay in the goal: `tools/build.sh`, which is the sandbox, and
`tools/make_challenges.py`, which writes the challenges and the list of jobs. The Lean release is the one the goal's
`lean-toolchain` names, and it is installed only if `lean-releases.json` here holds its SHA-256.

## What a run does

1. **Fetches the list of what earlier runs judged**, and a copy of Proving Ground's public ledger
   (`fetch_ledger.py`). Both lie outside the goal's directory, in a place the sandbox hides from a build. The goal
   is fetched with its whole history.
2. **Says what this part builds** (`selfcheck_changed.py --targets`, given that list): the challenges, this part's
   share of the files under `Proofs/` and `Cuts/` that no job reaches, and the answers of this part's jobs **that
   the run will not carry over**. An answer judged before, with every file it is built from unchanged, is not
   built again: a build would show nothing that is not known. Each answer is built by one part only.
3. **Builds that, inside the sandbox.** Only when the build ended well is the list of what was built written, to a
   place outside the goal's directory, where no build can write.
4. **Refuses a Lean file of the library that no step compiles** (`unread_lean.py`).
5. **Judges the answers that need it** (`selfcheck_changed.py`). There are five cases, and the file's own text
   says exactly when each holds:
   - *carried over*: the answer was accepted before, and nothing it could depend on has changed;
   - *carried over, though statement files changed*: none of the files that changed is one the answer's challenge
     or the answer imports, directly or through others. This is the case of a goal whose cuts bring their
     statements in modules of their own: a new cut then costs the answers that were there nothing. The imports are
     read from the files' text, and read widely; where they cannot be told for certain the case does not apply;
   - *built, not judged again*: the one thing that changed is that statements were added at the end of a file, or
     in a new file. Every statement the answer rests on is where it was, byte for byte. The build in step 2 has
     shown that it still builds; it is not built a second time;
   - *accepted by Proving Ground's judge*: the answer was never judged by a run of this check, and the public
     ledger says that the platform's judge accepted this very file, as an answer to this very problem, against a
     commit of the goal that is in its history. If the toolchain, the lake files, the challenge, the axioms the
     goal permits and every file the answer imports are what they were at that commit, it is carried over; if
     besides that the statements only grew, it is built by step 2 and not judged. The newest entry for the same
     answer must say accepted too. A copy of the ledger that is not a whole chain, from its first entry on with
     every hash recomputed, is not used at all;
   - *judged*: everything else. A byte changed in the middle of a statements file, an answer changed, a tool or a
     pin changed, or the weekly run.

## What changed against a goal's own copy, and what did not

- **The keys did not.** An answer's key is computed exactly as the copy in each goal computed it, so a goal that
  moves here keeps the list of what was judged. `test_shared.py` compares the two, line for line.
- **Each part builds its own answers only.** Before, every part built every answer and then built its own again.
  On a goal with 121 answers in four parts a change that only added statements took 58 minutes.
- **An answer that will be carried over is not built.** Before, each part built all its answers and then looked at
  what earlier runs had judged. On a goal with 121 answers in four parts, a run in which every answer was carried
  over took 13 minutes 55 seconds, nearly all of it that build. The same run without it took 1 minute 41 seconds
  ([the goal's pull request](https://github.com/colpg/proving-ground-sorting-networks/pull/11) has both).
- **An answer that the platform's judge accepted is not judged a second time.** Before, the first run after a merge
  judged again every answer that had come in since the goal's last run. On a goal that had 78 answers and cuts accepted in a
  day, a pull request that only added statements took 2 hours 53 minutes of a limit of 3 hours, in four parts, to
  repeat what six kernels had found the same day. With the ledger, a plan of that goal from an empty list reads:
  of 150 answers, 3 carried over, 128 to build and 19 to judge.
- **A goal with no answer yet** has nothing to judge, and that is no failure. Answers found by no job while there
  are files under `Proofs/` or `Cuts/` still is one.

## What it does not show

- That a statement says what its source says. That is a reading, by a person or an agent.
- For an answer that was *carried over, though statement files changed*: nothing is run at all. That rests on the
  reading of the imports, which is why it reads more than Lean does and gives up where it is not sure. A closing
  proof imports its cut's implication under `Cuts/`, which is in no key: the list notes those files too, and the
  case applies only while each is what was noted.
- For an answer that was *built, not judged again*: the judge's own comparison, its look at the axioms and the five
  other kernels are not repeated. They looked at the same statement and the same answer before. A goal that takes
  in another's text must still read that text. The weekly full run repeats everything.
- For an answer that was *accepted by Proving Ground's judge*: this check then says nothing of its own about that
  answer. It rests on the platform's verdict and on the ledger being the platform's: the copy is read over HTTPS
  and its chain of hashes is recomputed, but the signatures the entries carry are not checked here (the results
  repository's `tools/check_entry.py` does that for one entry). The weekly full run judges everything here too.
- Anything else about Proving Ground's own verdicts.

## The tests

`python3 test_selfcheck_changed.py <a goal with answers>` and `python3 test_shared.py <a goal with answers> <a goal
without>` replace the calls of `tools/build.sh` by a stand-in and run no Lean. The second one fails on each of four
altered copies of the tool: one that believes the list of built modules for answers it does not name, one that
lets that list stand in for the judge, one that drops the files no job reaches, and one with another key. For the
case of statement files that an answer does not import, the two together fail on each of fourteen more: copies that
let a changed statements file or a changed implication pass, that do not follow imports, that read less than is written (a name in French quotes, an
`import` that names no module, a module with no file, a lake file that moves a library, the name behind
`import all`, a second `import` on a line), that build too much or too little, and that let `--all` or a changed
answer through.
For the ledger, `test_selfcheck_changed.py` builds a ledger with a true chain and runs 21 cases on it; it
fails on each of twelve altered copies of the tool: ones that take an entry that says rejected, an acceptance that a
later entry took back, an entry for another problem, a commit outside the goal's history, other bytes, a broken chain; that do not compare the toolchain, the
files an answer imports or the permitted axioms; that take a statements file changed in the middle for a grown one,
or a grown one for an unchanged one; and that believe the ledger in a full run.
`python3 test_workflow.py` reads the workflow's text. The workflow `tests` runs all three on two public goals at
fixed commits.

Licence: Apache-2.0.
