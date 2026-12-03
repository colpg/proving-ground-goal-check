#!/usr/bin/env python3
"""test_shared.py GOAL_DIR [GOAL_WITHOUT_ANSWERS_DIR]

What selfcheck_changed.py does that a goal's own copy did not, shown on a throw-away clone of a goal that has answers
and carries the old copy under tools/. Lean is not run: the calls of tools/build.sh are replaced by a stand-in, as in
test_selfcheck_changed.py, which tests everything the two files have in common.

  1. THE KEYS ARE THE OLD KEYS. With --plan, this file run with --goal prints for every answer the key that the
     goal's own copy prints. So a goal that moves to the shared file keeps what was judged.
  2. --targets shares the build out: over K parts every job's answer is named exactly once, every part builds the
     challenges, and a file under Proofs/ that no job reaches is still named, once.
  3. --built: after the statements grew, an answer the build step built is accepted without a second build, and an
     answer it did not build is built again. Afterwards both are carried over.
  4. --built is no way round the judge: when a byte changed in the MIDDLE of a statements file, every answer is
     judged, whatever the file of built modules says. So is an answer that changed.
  5. A name that is no module name is not put on a command line: --targets stops.
  6. A goal with no file under Proofs/ and Cuts/ has nothing to judge, and that is no failure.
  7. The judging lines are the ones this test was written against (their hash), or JUDGE_VERSION was raised."""
import hashlib, json, os, re, runpy, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); TOOL = os.path.join(HERE, "selfcheck_changed.py")
JUDGING_SHA256 = "d9139228e35a40ec8e1b60369f16bba86eba9a262e195e506310c52fc9b8bb9e"
goal = os.path.abspath(sys.argv[1]); work = tempfile.mkdtemp(prefix="shared_test_")
repo = os.path.join(work, "goal"); state = os.path.join(work, "state.json"); built = os.path.join(work, "built.txt")
subprocess.run(["git", "clone", "-q", goal, repo], check=True)
OWN = os.path.join(repo, "tools", "selfcheck_changed.py"); assert os.path.isfile(OWN), "the goal carries no copy of its own to compare with"
git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(a), check=True, capture_output=True)
real_run = subprocess.run; calls = []


class R:
    def __init__(self, rc, out): self.returncode, self.stdout, self.stderr = rc, out, ""


def fake_run(cmd, *a, **k):
    if isinstance(cmd, list) and len(cmd) >= 2 and cmd[0] == "bash" and cmd[1].endswith("build.sh"):
        if cmd[2] == "--judge": calls.append(("judge", None)); return R(0, "Your solution is okay!\n")
        calls.append(("build", cmd[2])); return R(0, "")
    return real_run(cmd, *a, **k)


def run(tool, *flags):
    """(exit code, what it printed) of one run of a tool; the calls of build.sh are in `calls`."""
    del calls[:]; subprocess.run = fake_run; old_argv, old_cwd = sys.argv, os.getcwd(); sys.argv = [tool] + list(flags)
    out = tempfile.TemporaryFile("w+"); old_out = sys.stdout; sys.stdout = out; code = 0
    try: runpy.run_path(tool, run_name="__main__")
    except SystemExit as e: code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1); out.write("" if isinstance(e.code, int) or e.code is None else str(e.code) + "\n")
    finally: subprocess.run = real_run; sys.argv = old_argv; os.chdir(old_cwd); sys.stdout = old_out
    out.seek(0); return code, out.read()


def counts(text):
    m = re.search(r"(\d+) of (\d+) answers accepted: (\d+) judged now, (\d+) built again because the statements only grew, (\d+) carried over from earlier runs(?:, (\d+) built by this run's build step)?", text)
    assert m, text[-600:]
    return dict(judged=int(m.group(3)), built=int(m.group(4)), carried=int(m.group(5)), here=int(m.group(6) or 0), all=int(m.group(2)))


done = []
def ok(what, good, note=""):
    assert good, "%s: %s" % (what, note); done.append(what); print("ok   %s%s" % (what, (": " + note) if note else ""))


shared = lambda *flags: run(TOOL, *(list(flags) + ["--goal", repo]))
plan_lines = lambda text: sorted(l for l in text.split("\n") if re.match(r"(carried over|to build|to judge)\s", l))

# 1. the keys
c1, old = run(OWN, state, "--plan"); c2, new = shared(state, "--plan")
ok("the keys are the keys of the goal's own copy", c1 == 0 and c2 == 0 and plan_lines(old) == plan_lines(new) and len(plan_lines(new)) > 0, "%d answers, every line of the two plans the same" % len(plan_lines(new)))
jobs = json.load(open(os.path.join(repo, "judge_jobs.json"), encoding="utf-8")); N = len(jobs); modules = sorted(j["solution_module"] for j in jobs)

# 2. the targets, with a file that no job reaches
orphan = os.path.join(repo, "Proofs", "an_orphan_file.lean"); open(orphan, "w").write("-- reached by no job\n"); git("add", orphan); git("commit", "-qm", "an orphan")
K = 4; parts = []
for i in range(K):
    f = os.path.join(work, "targets%d.txt" % i); c, text = shared("--targets", f, "--shard", "%d/%d" % (i, K)); assert c == 0, text
    parts.append(open(f).read().split())
named = [m for p in parts for m in p if m != "Problems"]
ok("over %d parts every job's answer is a target exactly once" % K, sorted(m for m in named if m != "Proofs.an_orphan_file") == modules, "%d answers" % len(modules))
ok("  and every part builds the challenges", all(p[0] == "Problems" for p in parts))
ok("  and a file that no job reaches is a target of one part", named.count("Proofs.an_orphan_file") == 1)
f = os.path.join(work, "targets_all.txt"); c, text = shared("--targets", f); whole = open(f).read().split()
ok("  and with one part the targets are all of them", c == 0 and sorted(whole) == sorted(["Problems", "Proofs.an_orphan_file"] + modules))

# 3. the statements grew, and the build step built some of the answers
import tomllib
libs = [l["name"] for l in tomllib.load(open(os.path.join(repo, "lakefile.toml"), "rb"))["lean_lib"] if l["name"] not in ("Problems", "Proofs", "Cuts")]
stm = next(os.path.join(repo, l, f) for l in libs for f in sorted(os.listdir(os.path.join(repo, l))) if f == "Statements.lean")
c, text = shared(state); n = counts(text); ok("no list yet: everything is judged", c == 0 and n["judged"] == N and len(calls) == N)
open(stm, "a", encoding="utf-8").write("\n-- a statement added at the end\n"); git("commit", "-qam", "appended")
half = modules[: N // 2]; open(built, "w").write("Problems\n" + "".join(m + "\n" for m in half))
c, text = shared(state, "--built", built); n = counts(text)
ok("the statements grew: an answer the build step built is not built a second time", c == 0 and n["here"] == len(half) and n["judged"] == 0, "%d accepted as built by the build step" % n["here"])
ok("  and an answer it did not build IS built again", n["built"] == N - len(half) and sorted(m for k, m in calls) == sorted(set(modules) - set(half)) and all(k == "build" for k, m in calls), "%d built again" % n["built"])
c, text = shared(state, "--built", built); n = counts(text); ok("  and after that all are carried over", c == 0 and n["carried"] == N and not calls)
open(stm, "a", encoding="utf-8").write("\n-- more\n"); git("commit", "-qam", "appended again")
c, text = shared(state); n = counts(text); ok("without --built everything is built again, as before", c == 0 and n["built"] == N and n["here"] == 0 and len(calls) == N)

# 4. --built is no way round the judge
data = open(stm, "rb").read(); mid = len(data) // 2; open(stm, "wb").write(data[:mid] + b" " + data[mid:]); git("commit", "-qam", "a byte in the middle")
open(built, "w").write("Problems\n" + "".join(m + "\n" for m in modules))
c, text = shared(state, "--built", built); n = counts(text)
ok("A BYTE CHANGED IN THE MIDDLE of a statements file: everything is judged, though the file says all were built", c == 0 and n["judged"] == N and n["here"] == 0 and all(k == "judge" for k, m in calls) and len(calls) == N)
open(stm, "a", encoding="utf-8").write("\n-- and more\n"); first = module_path = os.path.join(repo, modules[0].replace(".", "/") + ".lean")
open(first, "a", encoding="utf-8").write("\n-- the answer changed\n"); git("commit", "-qam", "statements grew and an answer changed")
c, text = shared(state, "--built", built); n = counts(text)
ok("THE STATEMENTS GREW AND AN ANSWER CHANGED: that answer is judged, though the file says it was built", c == 0 and n["judged"] >= 1 and n["judged"] + n["here"] == N and n["built"] == 0, "%d judged, %d accepted as built" % (n["judged"], n["here"]))
c, text = shared(state, "--all", "--built", built); n = counts(text); ok("--all: everything is judged, whatever the file says", c == 0 and n["judged"] == N and n["here"] == 0)

# 5. a name that is no module name
bad = os.path.join(repo, "Proofs", "not a-module.lean"); open(bad, "w").write("-- x\n"); git("add", bad); git("commit", "-qm", "a strange file name")
c, text = shared("--targets", os.path.join(work, "t.txt")); ok("a file whose name is no module name stops --targets", c != 0 and "not a module name" in text, text.strip()[-70:])
git("rm", "-q", bad); git("commit", "-qm", "gone")

# 6. no answers at all: on a second goal, given as it was before its first answer
if len(sys.argv) > 2:
    empty = os.path.join(work, "empty"); subprocess.run(["git", "clone", "-q", os.path.abspath(sys.argv[2]), empty], check=True)
    assert not subprocess.run(["git", "-C", empty, "ls-files", "Proofs", "Cuts"], capture_output=True, text=True).stdout.strip(), "the second goal has answers"
    c, text = run(TOOL, state + ".empty", "--goal", empty)
    ok("a goal with no file under Proofs/ and Cuts/ has nothing to judge, and that is no failure", c == 0 and "no answer is present yet: nothing to judge" in text and not calls)
    f = os.path.join(work, "t_empty.txt"); c, text = run(TOOL, "--targets", f, "--goal", empty)
    ok("  and its build step still builds the challenges", c == 0 and open(f).read().split() == ["Problems"])

# 7. the judging lines
src = open(TOOL, encoding="utf-8").read(); block = src[src.index("# judging: begin"):src.index("# judging: end")]
ns = {}; exec(re.search(r"^JUDGE_VERSION = \d+$", src, re.M).group(0), ns)
h = hashlib.sha256(block.encode("utf-8")).hexdigest()
ok("the judging lines are the ones recorded here for JUDGE_VERSION %d" % ns["JUDGE_VERSION"], h == JUDGING_SHA256, "sha256 %s; if they were changed on purpose, raise JUDGE_VERSION and record the new hash" % h)
shutil.rmtree(work); print("%d checks, %d answers in %s: all as they must be" % (len(done), N, os.path.basename(goal)))
