#!/usr/bin/env python3
"""test_workflow.py     what the shared workflow must keep, read from its text. Needs PyYAML.

  - it is started only by another workflow (workflow_call), and its token can only read;
  - no step puts an input, a job output or anything else of the run into a command: they travel as environment
    variables, and the plan job matches each input against a pattern first;
  - every action is pinned by a full commit hash;
  - the step that builds comes before the step that judges, and the list of what was built is written by the build
    step alone, after the build, outside the goal's directory;
  - the judging step is given that list, and the list of what earlier runs judged keeps the names a goal's own
    workflow used (so a goal that moves here carries its list over);
  - the list of what earlier runs judged is fetched before the build list is written, the build list is given it,
    and a run that is to judge everything says so to the build list and to the judging step alike;
  - Mathlib is fetched only for a goal that asks for it, before anything of the goal is built, and the steps that
    fetch from the network have time limits of their own."""
import os, re, sys
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
w = yaml.safe_load(open(os.path.join(HERE, ".github", "workflows", "selfcheck.yml"), encoding="utf-8"))
wrong = 0


def same(label, got, want):
    global wrong
    good = got == want; wrong += not good
    print("%-5s %s" % ("ok" if good else "WRONG", label))
    if not good: print("      found:  %r\n      wanted: %r" % (got, want))


on = w.get(True) or w.get("on")
same("started by workflow_call and nothing else", sorted(on), ["workflow_call"])
same("its token can only read", w.get("permissions"), {"contents": "read"})
steps = [s for j in w["jobs"].values() for s in j["steps"]]
same("no step puts an expression into a command", [s.get("name") for s in steps if "${{" in str(s.get("run", ""))], [])
same("every action is pinned by a full commit hash", [s["uses"] for s in steps if "uses" in s and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}", s["uses"])], [])
same("the plan job matches ref, shards and also against patterns", all(x in w["jobs"]["plan"]["steps"][0]["run"] for x in ('"$CHECK_REF" =~ ^[0-9a-f]{40}$', '"$SHARDS" =~ ^[0-9]+$', '"$ALSO" =~')), True)
run = w["jobs"]["run"]["steps"]; names = [s.get("name") for s in run]
build = next(i for i, n in enumerate(names) if str(n).startswith("Build the library")); judge = next(i for i, n in enumerate(names) if str(n).startswith("Judge the answers"))
same("the build step comes before the judging step", build < judge, True)
same("the list of what was built is written by the build step alone", [n for s, n in zip(run, names) if "built.txt" in str(s.get("run", "")) and n not in (names[build], names[judge])], [])
b = run[build]["run"]
same("  after the build, with the shell set to stop at a failure", ("set -euo pipefail" in b, b.index("tools/build.sh") < b.index("built.txt")), (True, True))
same("  outside the goal's directory", '"$RUNNER_TEMP/built.txt"' in b, True)
same("the judging step is given that list", '--built "$RUNNER_TEMP/built.txt"' in run[judge]["run"], True)
n = next(s for s in run if s.get("id") == "names")["run"]
same("the list of earlier judgements keeps a goal's old names", ('part="part${SHARD}of${SHARDS}-"' in n, 'key=selfcheck-state-${REF_NAME}-${part}${RUN}' in n, 'base=selfcheck-state-${BASE_REF}-${part}' in n), (True, True, True))
# The build list leaves out the answers that the run will carry over, so it has to know what earlier runs judged.
targets = next(i for i, n in enumerate(names) if str(n).startswith("What this part builds")); restore = next(i for i, x in enumerate(run) if x.get("id") == "state")
same("the list of earlier judgements is fetched before the build list is written, and that before the build", restore < targets < build, True)
t = run[targets]["run"]
same("  and the build list is given that list, and --all when the whole goal is to be judged", ('--targets "$RUNNER_TEMP/targets.txt" "$RUNNER_TEMP/selfcheck-state.json"' in t, "$SELFCHECK_ALL" in t), (True, True))
same("  and the judging step is given --all by the same variable", "$SELFCHECK_ALL" in run[judge]["run"], True)
m = next(s for s in run if str(s.get("name", "")).startswith("Fetch Mathlib")); mi = run.index(m); inst = next(s for s in run if str(s.get("name", "")).startswith("Install the Lean release"))
same("Mathlib is fetched only for a goal that asks for it, in the goal's directory, before the build, and it checks that the pins did not move",
     (m.get("if"), m.get("working-directory"), mi < build, "git diff --exit-code lake-manifest.json" in m["run"], w[True if True in w else "on"]["workflow_call"]["inputs"]["mathlib"]["default"]),
     ("${{ inputs.mathlib }}", "goal", True, True, False))
same("the steps that fetch from the network have time limits of their own", (isinstance(inst.get("timeout-minutes"), int) and inst["timeout-minutes"] <= 15, isinstance(m.get("timeout-minutes"), int), "--max-time" in inst["run"]), (True, True, True))
led = next(s for s in run if str(s.get("name", "")).startswith("Fetch Proving Ground's public ledger")); li = run.index(led)
same("the ledger is fetched only when asked for, with a time limit, before the build list is written, and both calls of the tool are given it",
     (led.get("if"), isinstance(led.get("timeout-minutes"), int) and led["timeout-minutes"] <= 10, restore < li < targets, '--ledger "$RUNNER_TEMP/ledger.json"' in t, '--ledger "$RUNNER_TEMP/ledger.json"' in run[judge]["run"],
      w[True if True in w else "on"]["workflow_call"]["inputs"]["ledger"]["default"]),
     ("${{ inputs.ledger }}", True, True, True, True, True))
same("the goal is fetched with its history, which the comparison with an earlier commit needs", [s["with"].get("fetch-depth") for s in run if str(s.get("uses", "")).startswith("actions/checkout@") and s["with"].get("path") == "goal"], [0])
same("the goal is fetched without its credentials", [s["with"].get("persist-credentials") for s in run if str(s.get("uses", "")).startswith("actions/checkout@")], [False, False])
print("%d wrong" % wrong); sys.exit(1 if wrong else 0)
