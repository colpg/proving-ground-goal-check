#!/usr/bin/env python3
"""test_selfcheck_changed.py GOAL_DIR

Shows what selfcheck_changed.py decides, case by case, on a throw-away clone of a goal that has answers, without
running Lean: the two calls of tools/build.sh are replaced by a stand-in that says "accepted" or "built" (or, in one
case, "does not build"). Everything else is the tool as it is: its keys, its state file, its three decisions.

Each case says what must happen, and the test fails if anything else does. The cases that matter most are the ones
where an answer must NOT be let through cheaply: a byte changed in the middle of a statements file, an answer changed,
a judging tool changed, --all, and a build that fails after the statements grew. A new statements file that no answer
imports is the one case where nothing is built: test_shared.py has the cases around it."""
import json, os, re, runpy, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); TOOL = os.path.join(HERE, "selfcheck_changed.py")
goal = os.path.abspath(sys.argv[1]); work = tempfile.mkdtemp(prefix="selfcheck_test_")
repo = os.path.join(work, "goal"); state = os.path.join(work, "state.json")
subprocess.run(["git", "clone", "-q", goal, repo], check=True)
os.makedirs(os.path.join(repo, "tools"), exist_ok=True); shutil.copy(TOOL, os.path.join(repo, "tools", "selfcheck_changed.py"))
git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(a), check=True, capture_output=True)
git("add", "tools/selfcheck_changed.py"); git("commit", "-q", "-m", "the tool under test", "--allow-empty")
real_run = subprocess.run; BUILD_FAILS = [False]; calls = []


class R:
    def __init__(self, rc, out): self.returncode, self.stdout, self.stderr = rc, out, ""


def fake_run(cmd, *a, **k):
    if isinstance(cmd, list) and len(cmd) >= 2 and cmd[0] == "bash" and cmd[1].endswith("build.sh"):
        if cmd[2] == "--judge": calls.append("judge"); return R(0, "Your solution is okay!\n")
        calls.append("build"); return R(1, "error: does not build\n") if BUILD_FAILS[0] else R(0, "")
    return real_run(cmd, *a, **k)


def run(*flags):
    """(exit code, judged, built, carried) of one run of the tool in the clone."""
    del calls[:]; subprocess.run = fake_run; old_argv, old_cwd = sys.argv, os.getcwd(); sys.argv = [os.path.join(repo, "tools", "selfcheck_changed.py"), state] + list(flags)
    out = tempfile.TemporaryFile("w+"); old_out = sys.stdout; sys.stdout = out; code = 0
    try: runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as e: code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally: subprocess.run = real_run; sys.argv = old_argv; os.chdir(old_cwd); sys.stdout = old_out
    out.seek(0); text = out.read(); m = re.search(r"(\d+) of (\d+) answers accepted: (\d+) judged now, (\d+) built again because the statements only grew, (\d+) carried over", text)
    assert m, text[-600:]
    assert calls.count("judge") == int(m.group(3)) and calls.count("build") == int(m.group(4)), (calls.count("judge"), calls.count("build"), m.groups())
    return code, int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(2))


import tomllib
libs = [l["name"] for l in tomllib.load(open(os.path.join(repo, "lakefile.toml"), "rb"))["lean_lib"] if l["name"] not in ("Problems", "Proofs", "Cuts")]
stm = next(os.path.join(repo, l, f) for l in libs for f in sorted(os.listdir(os.path.join(repo, l))) if f == "Statements.lean")
answers = sorted(f for f in os.listdir(os.path.join(repo, "Proofs")) if f.endswith(".lean"))
assert answers, "the goal has no answers: nothing to test with"
append = lambda path, text: open(path, "a", encoding="utf-8").write(text)
done = []


def case(what, want, got):
    assert got[:4] == want, "%s: wanted (exit, judged, built, carried) = %s, got %s" % (what, want, got[:4]); done.append(what); print("ok   %s: %d judged, %d built, %d carried" % (what, got[1], got[2], got[3]))


N = run()[4]; os.remove(state)

# ---- the public ledger: an answer that Proving Ground's judge accepted is not judged a second time ------------------
# A ledger is made here, with a true chain, that says each answer of the clone was accepted at the clone's present
# commit. Each case starts with no list of earlier runs, so that only the ledger can spare an answer its judgement.
import hashlib, copy
sha = lambda b: hashlib.sha256(b).hexdigest()
head = lambda: git("rev-parse", "HEAD").stdout.decode().strip()
jobs = json.load(open(os.path.join(repo, "judge_jobs.json"), encoding="utf-8")); assert len(jobs) == N
ledger_file = os.path.join(work, "ledger.json")


def entries(commit):
    out = []
    for j in jobs:
        m = re.fullmatch(r"(proof of|implication of cut) ([A-Za-z0-9_']+)", j["label"])
        if not m: continue          # a second proof, a refutation: the ledger case does not cover those, and they are judged
        b = {"outcome": "accepted", "goal_commit": commit, "answer_sha256": sha(open(os.path.join(repo, j["solution_module"].replace(".", "/") + ".lean"), "rb").read())}
        b.update({"answer_kind": "proof", "problem": m.group(2)} if m.group(1) == "proof of" else {"answer_kind": "cut", "cut": m.group(2), "problem": "the_parent"})
        out.append(b)
    return out


def write_ledger(bodies, spoil=None):
    items, prev = [], ""
    for n, b in enumerate(bodies, 1):
        body = json.dumps(b, sort_keys=True); h = sha((prev + body).encode()); items.append({"seq": n, "prev_hash": prev or None, "hash": h, "body": body}); prev = h
    if spoil: spoil(items)
    json.dump({"items": items}, open(ledger_file, "w"))


def fresh(*flags):
    if os.path.exists(state): os.remove(state)
    return run("--ledger", ledger_file, *flags)


C0 = head(); good = entries(C0); write_ledger(good)
K = len(good); U = N - K; assert K >= 2, "the goal has fewer than two answers that the ledger case covers"
print("     (%d of the %d answers are of a kind the ledger case covers; the other %d are judged in every case below)" % (K, N, U))
led = lambda judged, built, carried: (0, judged + U, built - (U if built else 0), carried - (U if carried and not built else 0))          # what is wanted, given that U answers are always judged
case("THE LEDGER says every answer was accepted at this commit: none is judged, none is built", led(0, 0, N), fresh())
case("  and the control, the same with no ledger: every answer is judged", (0, N, 0, 0), (lambda: (os.remove(state), run())[1])())
case("  --all with the ledger: every answer is judged", (0, N, 0, 0), fresh("--all"))
bad = copy.deepcopy(good); bad[0]["outcome"] = "rejected"; write_ledger(bad)
case("an entry that says REJECTED spares nothing: that answer is judged", led(1, 0, N - 1), fresh())
bad = copy.deepcopy(good) + [dict(good[0], outcome="rejected")]; write_ledger(bad)
case("an entry that says accepted, with A LATER ONE FOR THE SAME BYTES THAT SAYS REJECTED, spares nothing", led(1, 0, N - 1), fresh())
bad = [dict(good[0], outcome="rejected")] + copy.deepcopy(good); write_ledger(bad)
case("  and the control: rejected first and accepted later, it is spared", led(0, 0, N), fresh())
bad = copy.deepcopy(good); bad[0]["problem" if bad[0]["answer_kind"] == "proof" else "cut"] = "another_one"; write_ledger(bad)
case("an entry for ANOTHER PROBLEM with the same bytes spares nothing: that answer is judged", led(1, 0, N - 1), fresh())
bad = copy.deepcopy(good); bad[0]["goal_commit"] = "0123456789abcdef0123456789abcdef01234567"; write_ledger(bad)
case("an entry that names A COMMIT THIS REPOSITORY DOES NOT HAVE spares nothing", led(1, 0, N - 1), fresh())
# a commit that the clone does hold, with the very same files, which is no ancestor of the commit being checked
aside = git("commit-tree", "HEAD^{tree}", "-m", "the same files, outside this history").stdout.decode().strip()
bad = copy.deepcopy(good); bad[0]["goal_commit"] = aside; write_ledger(bad)
case("an entry that names A COMMIT OUTSIDE THIS HISTORY spares nothing, though its files are the same", led(1, 0, N - 1), fresh())
bad = copy.deepcopy(good); bad[0]["answer_sha256"] = "0" * 64; write_ledger(bad)
case("an entry that names OTHER BYTES spares nothing", led(1, 0, N - 1), fresh())
write_ledger(good, spoil=lambda items: items[len(items) // 2].update(body=items[len(items) // 2]["body"] + " "))
case("A LEDGER WHOSE CHAIN DOES NOT HOLD is not used at all: every answer is judged", (0, N, 0, 0), fresh())
write_ledger(good, spoil=lambda items: items.pop(0))
case("A LEDGER THAT DOES NOT BEGIN AT ITS FIRST ENTRY is not used at all", (0, N, 0, 0), fresh())
write_ledger(good)
# what the verdict rested on, changed after the commit the ledger names
tc = os.path.join(repo, "lean-toolchain"); was_tc = open(tc).read(); open(tc, "w").write(was_tc.strip() + "-other\n"); git("commit", "-qam", "another toolchain")
case("THE TOOLCHAIN CHANGED since the commit the ledger names: every answer is judged", (0, N, 0, 0), fresh())
open(tc, "w").write(was_tc); git("commit", "-qam", "the toolchain as it was")
case("  and with the toolchain as it was, the ledger spares them again", led(0, 0, N), fresh())
gt = os.path.join(repo, "proving-ground", "goal.toml"); was_gt = open(gt, encoding="utf-8").read(); ax = re.search(r'^permitted_axioms = \[(.*)\]$', was_gt, re.M)
assert ax and ax.group(1).count(",") >= 1, "the goal's description names fewer than two permitted axioms: that case cannot be run here"
open(gt, "w", encoding="utf-8").write(was_gt.replace(ax.group(0), "permitted_axioms = [%s]" % ax.group(1).rsplit(",", 1)[0]))
subprocess.run([sys.executable, os.path.join("tools", "make_challenges.py")], cwd=repo, check=True, capture_output=True); git("add", "-A"); git("commit", "-qm", "one axiom fewer is permitted")
case("THE GOAL PERMITS FEWER AXIOMS than at the commit the ledger names: every answer is judged", (0, N, 0, 0), fresh())
git("reset", "-q", "--hard", "HEAD~1")
case("  and with the axioms as they were, the ledger spares them again", led(0, 0, N), fresh())
append(stm, "\n-- a statement added at the end, after the ledger's commit\n"); git("commit", "-qam", "appended after the ledger's commit")
case("THE STATEMENTS GREW since the commit the ledger names: every answer is built again, none judged", led(0, N, 0), fresh())
git("reset", "-q", "--hard", "HEAD~1")
data0 = open(stm, "rb").read(); mid0 = len(data0) // 2; open(stm, "wb").write(data0[:mid0] + b" " + data0[mid0:]); git("commit", "-qam", "a byte in the middle, after the ledger's commit")
case("A BYTE CHANGED IN THE MIDDLE of a statements file since then: every answer is judged", (0, N, 0, 0), fresh())
git("reset", "-q", "--hard", "HEAD~1")
append(os.path.join(repo, "Proofs", answers[0]), "\n-- the answer changed after the ledger's commit\n"); git("commit", "-qam", "an answer changed after the ledger's commit")
# exactly the changed answer and the answers that import it, directly or through others, are judged: no more, no fewer
imports = {j["solution_module"]: set(re.findall(r"^import\s+(Proofs\.[A-Za-z0-9_.']+)", open(os.path.join(repo, j["solution_module"].replace(".", "/") + ".lean"), encoding="utf-8").read(), re.M)) for j in jobs}
hit = {"Proofs." + answers[0][:-5]}
while True:
    more = {m for m, deps in imports.items() if deps & hit} - hit
    if not more: break
    hit |= more
covered = lambda j: bool(re.fullmatch(r"(proof of|implication of cut) ([A-Za-z0-9_']+)", j["label"]))
want = sum(1 for j in jobs if j["solution_module"] in hit or not covered(j))          # every job the change reaches, and every job of a kind the ledger case does not cover
got = fresh(); assert got[:4] == (0, want, 0, N - want), (got, want); done.append("ledger answer"); print("ok   AN ANSWER CHANGED since then: it and the %d that import it are judged, the others spared: %d judged, %d carried" % (want - 1, got[1], got[3]))
git("reset", "-q", "--hard", "HEAD~1")
case("  and back at that commit the ledger spares them all, and writes them into the list", led(0, 0, N), fresh())
case("  after which the list alone carries them, with no ledger", (0, 0, 0, N), run())
os.remove(state)
case("no list yet: everything is judged", (0, N, 0, 0), run())
case("nothing changed: everything is carried over", (0, 0, 0, N), run())
append(stm, "\n-- a statement added at the end\n"); git("commit", "-qam", "appended")
case("a statements file grew at its end: built again, not judged", (0, 0, N, 0), run())
case("and after that, carried over", (0, 0, 0, N), run())
new = os.path.join(repo, libs[0], "ANewModule.lean"); open(new, "w").write("-- a new module\n"); git("add", new); git("commit", "-qm", "new module")
case("a new file in a statements library, which nothing imports: carried over, with no build", (0, 0, 0, N), run())
# A file that the statements file imports is read by every answer through it: when it grows, they are built again.
under = [os.path.join(repo, m.replace(".", "/") + ".lean") for m in re.findall(r"^import\s+(\S+)", open(stm, encoding="utf-8").read(), re.M) if m.split(".")[0] in libs]
under = [f for f in under if os.path.isfile(f)]
if under:
    append(under[0], "\n-- a definition added at the end\n"); git("commit", "-qam", "a file the statements import grew")
    case("a file that the statements file imports grew at its end: built again, not carried over", (0, 0, N, 0), run())
else: print("     (this goal's statements file imports no other file of its library: that case is not run here)")
data = open(stm, "rb").read(); mid = len(data) // 2; open(stm, "wb").write(data[:mid] + b" " + data[mid:]); git("commit", "-qam", "a byte in the middle")
case("A BYTE CHANGED IN THE MIDDLE of a statements file: everything is judged", (0, N, 0, 0), run())
append(stm, "\n-- more at the end\n"); git("commit", "-qam", "appended again"); BUILD_FAILS[0] = True
case("the statements grew AND AN ANSWER NO LONGER BUILDS: refused, the check fails", (1, 0, N, 0), run()); BUILD_FAILS[0] = False
case("the same once the build passes: built again", (0, 0, N, 0), run())
append(os.path.join(repo, "Proofs", answers[0]), "\n-- the answer changed\n"); git("commit", "-qam", "an answer changed")
got = run(); assert got[0] == 0 and got[1] >= 1 and got[2] == 0 and got[1] + got[3] == N, got; done.append("answer"); print("ok   AN ANSWER CHANGED: it is judged (with any answer that imports it): %d judged, %d carried" % (got[1], got[3]))
append(stm, "\n-- and more\n"); append(os.path.join(repo, "Proofs", answers[0]), "\n-- changed again\n"); git("commit", "-qam", "both")
got = run(); assert got[0] == 0 and got[1] >= 1 and got[1] + got[2] == N and got[3] == 0, got; done.append("both"); print("ok   THE STATEMENTS GREW AND AN ANSWER CHANGED: that answer is judged, the others built: %d judged, %d built" % (got[1], got[2]))
case("--all: everything is judged whatever the list says", (0, N, 0, 0), run("--all"))
append(os.path.join(repo, "tools", "build.sh"), "\n# a judging tool changed\n"); git("commit", "-qam", "tool")
case("A JUDGING TOOL CHANGED: everything is judged", (0, N, 0, 0), run())
s = json.load(open(state)); k = next(iter(s["grown"])); s["grown"][k]["stmt"][os.path.relpath(stm, repo)][0] += 10 ** 9; json.dump(s, open(state, "w"))
append(stm, "\n-- once more\n"); git("commit", "-qam", "appended, with a list that claims a longer file than there is")
got = run(); assert got[0] == 0 and got[1] == 1 and got[2] == N - 1, got; done.append("lie"); print("ok   A LIST THAT CLAIMS MORE BYTES THAN THE FILE HAS is not believed: that answer is judged: %d judged, %d built" % (got[1], got[2]))
shutil.rmtree(work); print("%d cases, %d answers in %s: all as they must be" % (len(done), N, os.path.basename(goal)))
