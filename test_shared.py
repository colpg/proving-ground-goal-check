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
  7. The judging lines are the ones this test was written against (their hash), or JUDGE_VERSION was raised.
  8. NO STATEMENT FILE IT IMPORTS HAS CHANGED. A statements file that no answer imports is added, changed in its
     middle, joined by a second, and removed: each time every answer is carried over with no build, and --targets, given the list of
     what was judged, leaves those answers out of the build. Without the list, or with --all, --targets names every
     answer. A closing proof imports its cut's implication under Cuts/, which is in no key: when that file changes
     beside such a statements file, the answers that reach it are built again.
  9. THAT CASE IS NO WAY ROUND THE BUILD. A file the answers do import grew: they are built. And where the imports
     cannot be told for certain (a name in French quotes, an `import` that names no module, a module of the goal's
     own library that has no file, a lake file that gives a library a directory), an added file is handled as it was
     before there was such a case: every answer is built again. And the imports are read widely: a file named after
     `import all`, by a second `import` on one line, or in a comment counts as imported."""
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

# 8. statement files that no answer imports
apart = lambda text: int((re.search(r"; of those carried over, (\d+) had statement files change that they do not import", text) or [0, 0])[1])
lake0 = open(os.path.join(repo, "lakefile.toml"), encoding="utf-8").read(); stm0 = None
src_of = lambda m: open(os.path.join(repo, m.replace(".", "/") + ".lean"), encoding="utf-8").read()
closing = sorted(m for m in modules if m.startswith("Proofs.") and re.search(r"import\s+Cuts\.", src_of(m)))          # they import a file that is in no key
c, text = shared(state); n = counts(text); assert c == 0, text[-300:]
c, text = shared(state); n = counts(text); assert c == 0 and n["carried"] == N and not calls, "the goal is not at rest before the case: %s" % n
tfile = os.path.join(work, "t8.txt"); targets = lambda *flags: (shared("--targets", tfile, *flags)[0], open(tfile).read().split())
lone = os.path.join(repo, libs[0], "Statements_of_a_cut.lean")
steps = [("a statements file that no answer imports is added", lambda: open(lone, "w", encoding="utf-8").write("-- the statements of a cut, in a file of their own\ndef aNewDefinition : Nat := 1\n")),
         ("that file is changed in its middle", lambda: open(lone, "w", encoding="utf-8").write("-- the statements of a cut, in a file of their own\ndef aNewDefinition : Nat := 2\n")),
         ("a second such file is added", lambda: open(lone2, "w", encoding="utf-8").write("-- another\n")),
         ("the first of the two is removed", lambda: os.unlink(lone))]
lone2 = os.path.join(repo, libs[0], "Statements_of_another_cut.lean")
for label, change in steps:
    change(); git("add", "-A", libs[0]); git("commit", "-qm", label)
    c, named_ = targets(state)
    ok("%s: --targets, given the list, leaves every answer out of the build" % label, c == 0 and not set(named_) & set(modules) and named_[0] == "Problems", "%d answers left out, %d of them closing proofs" % (N, len(closing)))
    c2, all_ = targets(); c3, forced = targets(state, "--all")
    ok("  and without the list, or with --all, it names every answer", c2 == 0 and c3 == 0 and set(modules) <= set(all_) and set(modules) <= set(forced))
    open(built, "w").write("".join(m + "\n" for m in named_))
    c, text = shared(state, "--built", built); n = counts(text)
    ok("  and the run carries every answer over, with no build and no judgement", c == 0 and n["carried"] == N and apart(text) == N and n["judged"] == 0 and n["built"] == 0 and n["here"] == 0 and not calls, "%d carried over" % n["carried"])
    c, text = shared(state); n = counts(text); ok("  and after that all are carried over as judged before", c == 0 and n["carried"] == N and apart(text) == 0 and not calls)
# With the second file removed too, the files are what they were before the first was added: every answer has the key
# it was judged under then, and is carried over as judged before.
os.unlink(lone2); git("add", "-A", libs[0]); git("commit", "-qm", "both gone")
c, named_ = targets(state); c2, text = shared(state); n = counts(text)
ok("both files removed again: every answer has its old key, is left out of the build and is carried over", c == 0 and c2 == 0 and not set(named_) & set(modules) and n["carried"] == N and apart(text) == 0 and not calls)

# A closing proof imports its cut's implication under Cuts/, which is in no key. When that file changes together with
# a statements file that nothing imports, the answers that reach it are not carried over: they are built again.
if closing:
    cut = re.search(r"import\s+(Cuts\.[A-Za-z0-9_.']+)", src_of(closing[0])).group(1)
    def reaches(m, seen=None):
        seen = set() if seen is None else seen
        for x in re.findall(r"import\s+((?:Proofs|Cuts)\.[A-Za-z0-9_.']+)", src_of(m)):
            if x not in seen and os.path.isfile(os.path.join(repo, x.replace(".", "/") + ".lean")): seen.add(x); reaches(x, seen)
        return seen
    through = sorted(m for m in modules if m != cut and cut in reaches(m))
    open(os.path.join(repo, cut.replace(".", "/") + ".lean"), "a", encoding="utf-8").write("\n-- the implication changed\n")
    open(lone, "w", encoding="utf-8").write("-- a file that no answer imports\n"); git("add", "-A", libs[0]); git("commit", "-qam", "an implication changed, and a file that nothing imports was added")
    c, named_ = targets(state); c2, text = shared(state); n = counts(text); own = int(cut in modules)
    ok("AN IMPLICATION CHANGED beside such a file: the answers that reach it are built again, the implication is judged, the rest are carried over",
       c == 0 and c2 == 0 and set(through) <= set(named_) and n["built"] == len(through) and n["judged"] == own and n["carried"] == N - len(through) - own and apart(text) == n["carried"] and len(through) >= 1,
       "%d reach %s: %d built, %d judged, %d carried over" % (len(through), cut, n["built"], n["judged"], n["carried"]))
    os.unlink(lone); git("add", "-A", libs[0]); git("commit", "-qm", "gone"); c, text = shared(state, "--all"); assert c == 0
else: print("     (this goal has no closing proof: the case of a changed implication is not run here)")

# 9. that case is no way round the build
stm0 = open(stm, encoding="utf-8").read()
open(stm, "a", encoding="utf-8").write("\n-- a statement added at the end\n"); git("commit", "-qam", "a file the answers import grew")
c, named_ = targets(state); ok("a file the answers import grew: --targets names every answer", c == 0 and set(modules) <= set(named_))
c, text = shared(state); n = counts(text); ok("  and every answer is built again", c == 0 and n["built"] == N and n["carried"] == 0 and apart(text) == 0 and len(calls) == N and all(k == "build" for k, m in calls))


def at_rest(text_of_stm, lake=lake0):
    """The statements file and the lake file as given, committed, and everything judged under them."""
    open(stm, "w", encoding="utf-8").write(text_of_stm); open(os.path.join(repo, "lakefile.toml"), "w", encoding="utf-8").write(lake); git("commit", "-qam", "a state to start from", "--allow-empty")
    c, text = shared(state, "--all"); assert c == 0 and counts(text)["judged"] == N, text[-300:]


for i, (label, extra, lake) in enumerate([
        ("a name in French quotes in a file the answers import", "\n-- the name \u00abx y\u00bb\n", lake0),
        ("an `import` that names no module, in a comment of a file the answers import", "\n-- what we import, we state\n-- import.\n", lake0),
        ("a module of the goal's own library that has no file, named after `import` in a comment", "\n-- import %s.NoSuchFile\n" % libs[0], lake0),
        ("a lake file that gives a library a directory", "", lake0.replace('name = "%s"\n' % libs[0], 'name = "%s"\nsrcDir = "."\n' % libs[0], 1))]):
    assert lake == lake0 or lake != lake0 and 'srcDir = "."' in lake, "the lake file was not changed"
    at_rest(stm0 + extra, lake)
    extra_file = os.path.join(repo, libs[0], "Another_file_%d.lean" % i); open(extra_file, "w", encoding="utf-8").write("-- a file that no answer imports\n"); git("add", extra_file); git("commit", "-qm", "an added file")
    c, named_ = targets(state); c2, text = shared(state); n = counts(text)
    ok("%s: an added file is handled as before, and every answer is built again" % label, c == 0 and c2 == 0 and set(modules) <= set(named_) and n["built"] == N and n["carried"] == 0 and apart(text) == 0,
       "%d built, %d carried over" % (n["built"], n["carried"]))
    os.unlink(extra_file); git("commit", "-qam", "gone again")
# The control for those four: with the files as they were, the same added file is the case, and nothing is built.
at_rest(stm0)
extra_file = os.path.join(repo, libs[0], "Another_file_control.lean"); open(extra_file, "w", encoding="utf-8").write("-- a file that no answer imports\n"); git("add", extra_file); git("commit", "-qm", "an added file")
c, text = shared(state); n = counts(text)
ok("  and the control: with none of those four, the same added file leaves every answer carried over", c == 0 and n["carried"] == N and apart(text) == N and n["built"] == 0 and n["judged"] == 0 and not calls)
os.unlink(extra_file); git("commit", "-qam", "gone again"); c, text = shared(state, "--all"); assert c == 0

# The imports are read widely: a module named after `import all`, a second `import` on one line, and a module named in
# a comment all count as imported. A file named in one of those ways is then no file "that nothing imports".
kept = {k: os.path.join(repo, libs[0], "Named_%s.lean" % k) for k in ("after_all", "second_on_a_line", "first_on_a_line", "nowhere")}
for f in kept.values(): open(f, "w", encoding="utf-8").write("-- a file of the library\n")
git("add", "-A", libs[0]); git("commit", "-qm", "four files")
at_rest(stm0 + "\n-- import all %s.Named_after_all\n-- import %s.Named_first_on_a_line import %s.Named_second_on_a_line\n" % (libs[0], libs[0], libs[0]))
for k, how in (("after_all", "after `import all`"), ("second_on_a_line", "by a second `import` on one line"), ("first_on_a_line", "by the first `import` of that line")):
    open(kept[k], "a", encoding="utf-8").write("-- it grew\n"); git("commit", "-qam", "a named file grew")
    c, text = shared(state); n = counts(text)
    ok("a file named %s, in a comment of a file the answers import, grew: every answer is built again" % how, c == 0 and n["built"] == N and n["carried"] == 0 and apart(text) == 0, "%d built" % n["built"])
open(kept["nowhere"], "a", encoding="utf-8").write("-- it grew\n"); git("commit", "-qam", "a file named nowhere grew")
c, text = shared(state); n = counts(text)
ok("  and the control: a file that is named nowhere grew, and every answer is carried over", c == 0 and n["carried"] == N and apart(text) == N and not calls)
for f in kept.values(): os.unlink(f)
at_rest(stm0)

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
