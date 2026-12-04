#!/usr/bin/env python3
"""selfcheck_changed.py STATE_FILE [--all] [--plan] [--shard I/K] [--goal DIR] [--built FILE] [--ledger FILE]
selfcheck_changed.py --targets FILE [STATE_FILE] [--all] [--shard I/K] [--goal DIR] [--ledger FILE]

Judges the answers of this repository as tools/selfcheck.py does, with Lean's own judge inside the sandbox, with
one difference: an answer that was accepted before is not judged again while nothing it could depend on has
changed. On a goal with many answers the full check takes hours, and every accepted answer is a new commit.

What "nothing it could depend on" means. Each answer gets a key, a SHA-256 over:

  * the base: the toolchain, the lake files, the three tools that take part in judging (build.sh,
    make_challenges.py and this script) and every Lean file of the libraries that statements rest on, which are
    the libraries the lake file names other than Problems, Proofs and Cuts;
  * the job: its challenge file, its theorem names and the axioms it may use;
  * the answer file itself, and every file under Proofs/ that it imports, directly or through another.

Not in a key, because none of it can change a verdict: a manifest's note, a README, another problem's challenge,
another answer, a tool that does not judge (the daily comparison with the sources, say), a workflow file. What a
manifest says that does matter, the challenge's name, the theorem's names and the axioms, is in the job.

An answer is carried over only when a key equal to its present key is in STATE_FILE, and a key is written there
only after the judge accepted that answer in a run of this script. Change one byte of an answer, of a statement,
of a tool or of a pin, and the key is another: the answer is judged again. STATE_FILE is kept between runs by the
workflow's cache. A run with --all judges everything whatever the file says, and the workflow does that weekly.

One case more, for a goal that takes in new statements: THE STATEMENTS ONLY GREW. If the one thing that changed for an
answer is that Lean files of the statement libraries got longer at their ends, or that there are new ones, then every
statement the answer could rest on is, byte for byte, where it was. Such an answer is not judged again. It is BUILT
again, inside the sandbox, with the statements as they are now: if text added below broke it (a name it also declares,
say), the build fails and so does this check. What a build does not repeat is the judge's own comparison, its look at the axioms
and the five other kernels, which looked at the same statement and the same answer before. So a goal that takes in
another's text must still read that text for axioms and for words that change how a later proof is found. The weekly run with --all repeats those
too. For this the file keeps, for each answer, a hash of everything in its key but the statement libraries, and the
length and SHA-256 of each of their files as they were. "Longer at the end" is checked on the bytes: the old length's
worth of the present file must have the old hash. An import added at the top of a file changes its first bytes, so a
statements file that imports something new is not such a case, and everything is judged.

And one more, for a goal whose cuts bring their statements in modules of their own: NO STATEMENT FILE IT IMPORTS HAS
CHANGED. A statement file is then added, or changed, that an answer's challenge and the answer do not import, directly
or through other files. Nothing that such an answer is built from is another than it was: it is carried over, with no
build and no judgement. For this the imports are read from the files' text, and read widely: every module named after
the word `import` anywhere in a file counts, in a comment too, so that the files found are at least those Lean reads.
Where that cannot be told for certain (an `import` that is not followed by a plain module name, a file with a name in
French quotes, a module of the goal's own libraries with no file, a lake file that puts a library elsewhere than in a
directory of its name), this case does not apply, and the answer goes the way it went before: built again if the
statements only grew, and judged otherwise. The statement files that are reached must be the very bytes they were, not
only begin with them. An answer can also reach a file that is in no key: a closing proof imports its cut's
implication under Cuts/. For each answer the file notes those files too, with length and SHA-256, and the case applies
only while each is what was noted.

And a last one, for an answer that this repository's own runs have never judged: THE PLATFORM'S JUDGE ACCEPTED THIS
VERY FILE. A file under Proofs/ is put there by Proving Ground after its judge accepted it, and the public ledger says
against which commit of the goal and which bytes. With --ledger FILE, a copy of that ledger (fetch_ledger.py writes
one), such an answer is not judged a second time while everything the verdict rested on is what it was at that commit;
if the statements only grew since, it is built again, as above. What is asked of an entry is written out at
from_ledger() below, and the copy is used only if it is a whole chain: every entry from the first, each hash
recomputed. Without this, a pull request to a goal with many new answers judged every one of them again, on the same
machines, hours after the platform had. What it rests on that the other cases do not: that the ledger served over
HTTPS is the platform's ledger. The signatures the entries carry are not checked here.

--plan judges nothing: it prints, for each answer, its key and whether it would be judged, built or carried over.

--shard I/K takes only the answers whose label falls into part I of K (by a hash of the label, so that an answer
stays in its part when others are added). A workflow runs the K parts as K jobs side by side, each with a state
file of its own, and a full pass over a goal with many heavy answers takes a K-th of the time.

--goal DIR names the goal's repository. Without it the goal is the repository this file stands in, under tools/: so
the same file serves as a goal's own copy and as the one a shared workflow runs from a checkout of its own.

--targets FILE judges nothing and builds nothing: it writes to FILE what the build step of this part has to build,
one module or library to a line. That is every challenge (the library Problems), the answer of each of this part's
jobs, and every other Lean file under Proofs/ and Cuts/ that no job reaches, shared out among the parts in the same
way. Over all parts everything is built that a build of the whole goal builds, and each answer by one part only.
Given STATE_FILE as well, it leaves out the answers that the run will carry over: those judged before under their
present key, and those of the case NO STATEMENT FILE IT IMPORTS HAS CHANGED. Building such an answer again would
show nothing: every file it is built from is what it was when the judge accepted it. With --all nothing is left out,
as nothing is carried over.

--built FILE names the modules that the build step of THIS run has built, with the statements as they are now (the
workflow writes the file only after that build ended well, and outside the goal's directory, where no build can
write). For such an answer the case THE STATEMENTS ONLY GREW asks for nothing more: what "built again" would show,
that the answer still builds under the longer statements, the build step has shown minutes before. It is accepted
as built, and not built a second time. Without --built, or for an answer not named there, it is built again as before.

An answer counts as accepted only when the judge exits with 0 AND prints its closing line, as in selfcheck.py.
No answers found while there are files under Proofs/ or Cuts/ is a failure of this check, not a pass; a goal that has
no such file yet has nothing to judge. Needs Python 3.11, git, and what tools/build.sh needs."""
import hashlib, json, os, re, subprocess, sys, tempfile, time

argv = sys.argv[1:]; STARTED_IN = os.getcwd()
# What a verdict means: how an answer is judged and when it counts as accepted. It is 1 for the tool as every goal
# has carried it since 2026-11-30, and the keys below are then exactly the keys that tool wrote, so that a goal
# which moves to a shared copy of this file keeps what was judged. RAISE IT when the judging itself changes (the
# lines between "judging: begin" and "judging: end"): every answer is then judged again, everywhere.
JUDGE_VERSION = 1


def taken(name):
    """The value of an option that takes one, removed from argv. None when the option is not given."""
    if name not in argv: return None
    at = argv.index(name)
    if at + 1 >= len(argv) or argv[at + 1].startswith("--"): sys.exit(name + " takes a value")
    value = argv[at + 1]; del argv[at:at + 2]; return value


away = lambda p: None if p is None else os.path.join(STARTED_IN, p)          # a path given on the command line, kept through the chdir
GOAL, BUILT_FILE, TARGETS, LEDGER_FILE = away(taken("--goal")), away(taken("--built")), away(taken("--targets")), away(taken("--ledger"))
ROOT = os.path.abspath(GOAL) if GOAL else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
SHARD = None
if "--shard" in argv:
    at = argv.index("--shard"); m = re.fullmatch(r"(\d+)/(\d+)", argv[at + 1] if at + 1 < len(argv) else "")
    if not m or not int(m.group(1)) < int(m.group(2)): sys.exit("--shard takes I/K with I below K")
    SHARD = (int(m.group(1)), int(m.group(2))); del argv[at:at + 2]
args = [x for x in argv if not x.startswith("--")]
ALL, PLAN = "--all" in argv, "--plan" in argv
if len(args) not in ((0, 1) if TARGETS else (1,)) or [x for x in argv if x.startswith("--") and x not in ("--all", "--plan")] or (TARGETS and (PLAN or BUILT_FILE)):
    sys.exit("usage: selfcheck_changed.py STATE_FILE [--all] [--plan] [--shard I/K] [--goal DIR] [--built FILE] [--ledger FILE]   or   selfcheck_changed.py --targets FILE [STATE_FILE] [--all] [--shard I/K] [--goal DIR] [--ledger FILE]")
STATE = away(args[0]) if args else None
BUILT = set(open(BUILT_FILE, encoding="utf-8").read().split()) if BUILT_FILE and os.path.isfile(BUILT_FILE) else set()


def sha(data): return hashlib.sha256(data).hexdigest()


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8")
    return sorted(p for p in out.split("\0") if p)


JUDGING_TOOLS = ("tools/build.sh", "tools/make_challenges.py", "tools/selfcheck_changed.py")
NOT_STATEMENTS = ("Problems", "Proofs", "Cuts")


def base_files():
    """What every verdict rests on: the toolchain, the lake files, the tools that judge, and the Lean files of the
    libraries that statements are written in. Read from the lake file, so that a directory of Lean files which is no
    library of the goal (reference proofs, pilots) is not counted, and a new library is."""
    import tomllib
    libs = [l["name"] for l in tomllib.load(open("lakefile.toml", "rb")).get("lean_lib", [])]
    assert libs and set(NOT_STATEMENTS) & set(libs), "lakefile.toml does not name the libraries this script expects"
    stem = [l for l in libs if l not in NOT_STATEMENTS]
    keep = []
    for p in tracked():
        if p in ("lean-toolchain", "lakefile.toml", "lake-manifest.json") or p in JUDGING_TOOLS: keep.append(p)
        elif p.endswith(".lean") and any(p == l + ".lean" or p.startswith(l + "/") for l in stem): keep.append(p)
    for needed in ("lean-toolchain", "lakefile.toml", "tools/build.sh", "tools/make_challenges.py"):
        assert needed in keep, "the repository has no " + needed
    return keep


def base_key():
    h = hashlib.sha256()
    if JUDGE_VERSION != 1: h.update(b"judge version %d\n" % JUDGE_VERSION)
    for p in base_files():
        h.update(p.encode("utf-8") + b"\0" + sha(open(p, "rb").read()).encode("ascii") + b"\n")
    return h.hexdigest()


def statement_files():
    """The Lean files of the statement libraries: the part of the base that may grow without a new judgement."""
    return [p for p in base_files() if p.endswith(".lean")]


def rest_key(j):
    """A hash of everything in an answer's key except the statement libraries' Lean files."""
    h = hashlib.sha256()
    if JUDGE_VERSION != 1: h.update(b"judge version %d\n" % JUDGE_VERSION)
    for p in base_files():
        if not p.endswith(".lean"): h.update(p.encode("utf-8") + b"\0" + sha(open(p, "rb").read()).encode("ascii") + b"\n")
    h.update(json.dumps({k: j[k] for k in ("challenge_module", "solution_module", "theorem_names", "permitted_axioms")}, sort_keys=True).encode("utf-8") + b"\n")
    files = sorted(closure(module_file(j["solution_module"]))); challenge = module_file(j["challenge_module"])
    if not files or not os.path.isfile(challenge): return None
    for p in [challenge] + files: h.update(p.encode("utf-8") + b"\0" + sha(open(p, "rb").read()).encode("ascii") + b"\n")
    return h.hexdigest()


def only_grew(old):
    """Every statement file that was there then is there now and begins with the bytes it had then."""
    if not isinstance(old, dict) or not old: return False
    for p, was in old.items():
        if not (isinstance(was, list) and len(was) == 2 and isinstance(was[0], int) and isinstance(was[1], str)) or not os.path.isfile(p): return False
        data = open(p, "rb").read()
        if len(data) < was[0] or sha(data[:was[0]]) != was[1]: return False
    return True


def module_file(module): return module.replace(".", "/") + ".lean"


def closure(path, seen=None):
    """The answer file and every file under Proofs/ it imports, directly or through another."""
    seen = set() if seen is None else seen
    if path in seen or not os.path.isfile(path): return seen
    seen.add(path)
    for m in re.finditer(r"^\s*(?:public\s+|private\s+|meta\s+)*import\s+(?:all\s+)?(Proofs\.[A-Za-z0-9_.']+)", open(path, encoding="utf-8", errors="replace").read(), flags=re.M):
        closure(module_file(m.group(1)), seen)
    return seen


NAME_ = r"[A-Za-z_][A-Za-z0-9_']*(?:\.[A-Za-z_][A-Za-z0-9_']*)*"
IMPORT_WORD = re.compile(r"(?<![\w.'])import(?![\w'])")
IMPORT_NAME = re.compile(r"(?<![\w.'])import\s+(%s)(?![\w'.])" % NAME_)
IMPORT_ALL_NAME = re.compile(r"(?<![\w.'])import\s+all\s+(%s)(?![\w'.])" % NAME_)


_NAMED = {}          # what named_imports() found, by file: one run reads each file once


def named_imports(path):
    """Every module that a Lean file names after the word `import`, anywhere in its text, or None when that cannot
    be told for certain. It reads widely on purpose: a module named in a comment counts, and after `import all` both
    `all` and the name behind it count. More than Lean reads is no harm here. Less would be: so a file in which an
    `import` is not followed by a plain module name, or which holds a name in French quotes, is not read at all."""
    if path in _NAMED: return _NAMED[path]
    try: text = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError): text = None
    names = None if text is None or "\u00ab" in text or "\u00bb" in text else IMPORT_NAME.findall(text)
    if names is not None and len(names) != len(IMPORT_WORD.findall(text)): names = None
    _NAMED[path] = None if names is None else set(names) | set(IMPORT_ALL_NAME.findall(text))
    return _NAMED[path]


def lake_libraries():
    """The names of the goal's libraries, or None when the lake file gives one of them more than a name and globs:
    then a module's file need not be where its name says."""
    import tomllib
    libs = tomllib.load(open("lakefile.toml", "rb")).get("lean_lib", [])
    if not libs or any(not isinstance(l, dict) or set(l) - {"name", "globs"} or not isinstance(l.get("name"), str) for l in libs): return None
    return {l["name"] for l in libs}


def reach(starts):
    """Every file of the goal that the files in `starts` import, directly or through others, themselves included.
    None when that cannot be told for certain: see named_imports(), and a module of one of the goal's own libraries
    that has no file."""
    libs = lake_libraries()
    if libs is None: return None
    seen, todo = set(), list(starts)
    while todo:
        p = todo.pop()
        if p in seen: continue
        if not os.path.isfile(p): return None
        seen.add(p); mods = named_imports(p)
        if mods is None: return None
        for m in sorted(mods):
            f = module_file(m)
            if os.path.isfile(f): todo.append(f)
            elif m.split(".")[0] in libs: return None
    return seen


def beside(j, now):
    """The files that an answer's challenge and the answer import which are neither statement files nor in the
    answer's own key (an implication under Cuts/ that a closing proof imports is one), each with its length and
    its SHA-256. None when the imports cannot be told for certain."""
    challenge, answer = module_file(j["challenge_module"]), module_file(j["solution_module"])
    files = reach([challenge, answer])
    if files is None: return None
    keyed = {challenge} | closure(answer)
    return {p: [os.path.getsize(p), sha(open(p, "rb").read())] for p in sorted(files) if p not in now and p not in keyed}


def untouched(j, was, now):
    """The case NO STATEMENT FILE IT IMPORTS HAS CHANGED. `was` is what was noted when the answer was last accepted:
    under `stmt` each statement file there was, and under `more` each other file the answer reached outside its own
    key, all with length and SHA-256. True when every statement file that the answer's challenge and the answer
    import now is, byte for byte, what was noted, and so is every such other file. False when it is not so, when
    nothing was noted, and when the imports cannot be told for certain."""
    old, more = was.get("stmt"), was.get("more")
    if not isinstance(old, dict) or not old or not isinstance(more, dict): return False
    challenge, answer = module_file(j["challenge_module"]), module_file(j["solution_module"])
    files = reach([challenge, answer])
    if files is None: return False
    keyed = {challenge} | closure(answer)
    for p in files:
        if p in now:
            if old.get(p) != now[p]: return False
        elif p not in keyed and more.get(p) != [os.path.getsize(p), sha(open(p, "rb").read())]: return False
    return True


def job_key(base, j):
    h = hashlib.sha256()
    h.update(base.encode("ascii") + b"\n")
    h.update(json.dumps({k: j[k] for k in ("challenge_module", "solution_module", "theorem_names", "permitted_axioms")}, sort_keys=True).encode("utf-8") + b"\n")
    files = sorted(closure(module_file(j["solution_module"])))
    if not files: return None                      # the answer file is missing: never carried over
    challenge = module_file(j["challenge_module"])
    if not os.path.isfile(challenge): return None  # so is one without its challenge
    files = [challenge] + files
    for p in files: h.update(p.encode("utf-8") + b"\0" + sha(open(p, "rb").read()).encode("ascii") + b"\n")
    return h.hexdigest()


# ---- what Proving Ground's own judge accepted: the public ledger ----------------------------------------------------

def read_ledger(path):
    """The entries of a copy of Proving Ground's public ledger, by the SHA-256 of the answer each names; or
    None, with the reason, when the copy is not a whole chain. A whole chain is: entries numbered 1 to n with none
    missing, each naming the hash of the one before, and each hash the SHA-256 of that hash followed by the entry's
    body. A copy that fails this is not used at all: a part of a chain proves nothing about what was left out."""
    try: data = json.load(open(path, encoding="utf-8"))
    except Exception as e: return None, "it could not be read (%s)" % e
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items: return None, "it holds no entries"
    by, prev = {}, ""
    for n, e in enumerate(items, 1):
        if not isinstance(e, dict) or e.get("seq") != n or not isinstance(e.get("body"), str) or not isinstance(e.get("hash"), str):
            return None, "entry %d is missing or out of place" % n
        if (e.get("prev_hash") or "") != prev or sha((prev + e["body"]).encode("utf-8")) != e["hash"]:
            return None, "entry %d does not continue the chain" % n
        prev = e["hash"]
        try: b = json.loads(e["body"])
        except ValueError: continue
        if isinstance(b, dict) and isinstance(b.get("answer_sha256"), str):          # every verdict on these bytes, whatever it says
            by.setdefault(b["answer_sha256"], []).append(dict(b, seq=n))
    return by, "%d entries, a whole chain" % len(items)


def at_commit(commit, path):
    """The bytes of a file at a commit of this repository, or None when the commit has no such file."""
    r = subprocess.run(["git", "cat-file", "blob", "%s:%s" % (commit, path)], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def same_as_at(commit, path):
    """A file is, byte for byte, what it was at that commit; a file that is in neither counts as the same."""
    was = at_commit(commit, path)
    if not os.path.isfile(path): return was is None
    return was is not None and open(path, "rb").read() == was


def axioms_at(data):
    """What a goal's own description says about axioms, read from its bytes: the value of `permitted_axioms`."""
    import tomllib
    try: return json.dumps(tomllib.loads(data.decode("utf-8")).get("permitted_axioms"), sort_keys=True)
    except Exception: return None


LEDGER, LEDGER_SAYS = (read_ledger(LEDGER_FILE) if LEDGER_FILE and os.path.isfile(LEDGER_FILE) else (None, "no copy was given" if not LEDGER_FILE else "the copy is not there"))


def from_ledger(j):
    """THE PLATFORM'S JUDGE ACCEPTED THIS VERY FILE. An answer under Proofs/ is put there by Proving Ground after its
    judge, six kernels on a machine of its own, accepted it against the goal as it was at one commit, and the public
    ledger says which commit and which bytes. Such an answer need not be judged a second time here, as long as
    everything the verdict rested on is still what it was at that commit. This returns ("known", entry) when that is
    so, ("grew", entry) when the one difference is that statement files got longer at their ends or that there are
    new ones (the answer is then BUILT again, as in the case THE STATEMENTS ONLY GREW), and None otherwise.

    What is asked, all of it, for an entry of the ledger to count:
      * the entry says accepted, and names the SHA-256 of the answer file as it is now;
      * it is an entry for this very job: a proof of this problem, or the implication of this cut. The same bytes
        accepted as an answer to another problem say nothing here;
      * the NEWEST entry of the ledger for this job and these bytes says accepted too. A judgement that was
        repeated later and went the other way takes the earlier one with it;
      * the commit it names is an ancestor of the commit being checked, so it is this repository's own history;
      * the toolchain, the lake files, the challenge file, the axioms the goal permits, every file under Proofs/ that
        the answer imports and every other file it reaches outside the statement libraries are, byte for byte, what
        they were at that commit;
      * every statement file that was there at that commit is there now and begins with the bytes it had.
    Where the imports cannot be told for certain, nothing is taken from the ledger. The tools that judge HERE are not
    asked about: the verdict is the platform's, made by its tools, not by this repository's."""
    if not LEDGER: return None
    m = re.fullmatch(r"(proof of|implication of cut) ([A-Za-z0-9_']+)", j["label"])
    answer, challenge = module_file(j["solution_module"]), module_file(j["challenge_module"])
    if not m or not os.path.isfile(answer) or not os.path.isfile(challenge): return None
    files = reach([challenge, answer])
    if files is None: return None
    stmts = set(statement_files()); others = sorted(p for p in files if p not in stmts and p != answer)
    is_mine = lambda e: (e.get("answer_kind") == "proof" and e.get("problem") == m.group(2)) if m.group(1) == "proof of" else (e.get("answer_kind") == "cut" and e.get("cut") == m.group(2))
    mine = sorted((e for e in LEDGER.get(sha(open(answer, "rb").read()), []) if is_mine(e)), key=lambda e: -e["seq"])
    if not mine or mine[0].get("outcome") != "accepted": return None
    for e in mine:
        c = e.get("goal_commit")
        if e.get("outcome") != "accepted" or not isinstance(c, str) or not re.fullmatch(r"[0-9a-f]{40}", c): continue
        if subprocess.run(["git", "merge-base", "--is-ancestor", c, "HEAD"], capture_output=True).returncode != 0: continue
        if not all(same_as_at(c, p) for p in ["lean-toolchain", "lakefile.toml", "lake-manifest.json"] + others): continue
        goal_now, goal_then = (open("proving-ground/goal.toml", "rb").read() if os.path.isfile("proving-ground/goal.toml") else b""), at_commit(c, "proving-ground/goal.toml") or b""
        if axioms_at(goal_now) is None or axioms_at(goal_now) != axioms_at(goal_then): continue
        then = subprocess.run(["git", "ls-tree", "-r", "--name-only", "-z", c], capture_output=True)
        if then.returncode != 0: continue
        libs = {p.split("/")[0] for p in stmts} | {p[:-5] for p in stmts if "/" not in p}
        were = [p for p in then.stdout.decode("utf-8").split("\0") if p.endswith(".lean") and (p.split("/")[0] in libs or p[:-5] in libs)]
        grew = any(p not in were for p in stmts); ok = bool(were)
        for p in were:
            was = at_commit(c, p); cur = open(p, "rb").read() if os.path.isfile(p) else None
            if was is None or cur is None or not cur.startswith(was): ok = False; break
            grew = grew or len(cur) != len(was)
        if ok: return ("grew" if grew else "known"), e
    return None


TOOL = [sys.executable, os.path.join("tools", "make_challenges.py")]
for step in (["--check"], ["--jobs", "judge_jobs.json"]):
    if subprocess.run(TOOL + step).returncode != 0: sys.exit("make_challenges.py %s failed" % step[0])
jobs = json.load(open("judge_jobs.json", encoding="utf-8"))
answer_files = [p for p in tracked() if p.endswith(".lean") and (p.startswith("Proofs/") or p.startswith("Cuts/"))]
in_part = lambda name: SHARD is None or int(sha(name.encode("utf-8"))[:12], 16) % SHARD[1] == SHARD[0]
state = {"accepted": {}}
if STATE and os.path.exists(STATE):
    try:
        loaded = json.load(open(STATE, encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("accepted"), dict): state = loaded
        else: print("the state file is not in the expected form: everything is judged")
    except Exception as e:
        print("the state file could not be read (%s): everything is judged" % e)
elif STATE:
    print("no state file: everything is judged")
if not isinstance(state.get("grown"), dict): state["grown"] = {}
base = base_key()
now = {p: [os.path.getsize(p), sha(open(p, "rb").read())] for p in statement_files()}


def fate(j, key, rk):
    """What is done with one answer: `known` (judged before under this key), `apart` (no statement file it imports
    has changed), `grew` (the statements only grew at their ends) or `judge`."""
    if ALL or key is None: return "judge"
    if key in state["accepted"]: return "known"
    was = state["grown"].get(j["label"])
    if rk is not None and isinstance(was, dict) and was.get("rest") == rk:
        if untouched(j, was, now): return "apart"
        if only_grew(was.get("stmt")): return "grew"
    # Nothing of this repository's own runs covers it. The platform's judge may have accepted this very file.
    led = from_ledger(j)
    if led: FROM_LEDGER[j["label"]] = led[1]; return "ledger" if led[0] == "known" else "grew"
    return "judge"


FROM_LEDGER = {}          # by label: the ledger entry an answer's fate rests on, when it rests on one
if LEDGER_FILE: print("Proving Ground's ledger: %s%s" % (LEDGER_SAYS, "" if LEDGER else ": NOTHING IS TAKEN FROM IT"), flush=True)

if TARGETS:
    # What this part's build step builds. A name goes into a command line, so each is held to the form of a module name.
    reached = set()
    for j in jobs: closure(module_file(j["solution_module"]), reached)
    out = (["Problems"] if any(p.startswith("Problems/") and p.endswith(".lean") for p in tracked()) else [])
    # With the list of what earlier runs judged, an answer that the run will carry over is not built again.
    kept = [j for j in jobs if in_part(j["label"]) and STATE and fate(j, job_key(base, j), rest_key(j)) in ("known", "apart", "ledger")]
    jobs_built = [j for j in jobs if in_part(j["label"]) and j not in kept]
    out += [j["solution_module"] for j in jobs_built]
    out += [p[:-5].replace("/", ".") for p in answer_files if p not in reached and in_part(p)]          # a file no job reaches is still built, by one part
    out = list(dict.fromkeys(out))
    for m in out:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*", m): sys.exit("not a module name, and so not built: %r" % m)
    with open(TARGETS, "w", encoding="utf-8") as f: f.write("".join(m + "\n" for m in out))
    print("%s%d target(s) for the build step: the challenges, %d answer(s) of %d job(s), %d file(s) that no job reaches%s" % (
        ("part %d of %d: " % SHARD) if SHARD else "", len(out), len(jobs_built), len(jobs), sum(p not in reached and in_part(p) for p in answer_files),
        "; %d answer(s) of this part are left out, since the run will carry them over" % len(kept) if STATE else ""))
    sys.exit(0)
if not jobs:
    if not answer_files: print("no answer is present yet: nothing to judge"); sys.exit(0)
    sys.exit("no answers to judge, though there are files under Proofs/ or Cuts/: that is a failure of this check, not a pass")
if SHARD:
    total = len(jobs)
    jobs = [j for j in jobs if in_part(j["label"])]
    print("part %d of %d: %d of the goal's %d answers" % (SHARD[0], SHARD[1], len(jobs), total), flush=True)

bad = judged = carried = built = built_here = apart = ledger = 0


def remember(j, rk):
    """Note, for the case that the statements change: what this answer's key held besides them, what they were, and
    what else the answer reached that is in no key."""
    note = {"rest": rk, "stmt": now, "more": beside(j, now)}
    if rk is not None and state["grown"].get(j["label"]) != note:
        state["grown"][j["label"]] = note
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)


for j in jobs:
    key = job_key(base, j); rk = rest_key(j); what = fate(j, key, rk)
    known, grew = what in ("known", "apart", "ledger"), what == "grew"
    led = FROM_LEDGER.get(j["label"]); said = " (Proving Ground's judge accepted this file: ledger entry %d, at commit %s)" % (led["seq"], led["goal_commit"][:7]) if led else ""
    if PLAN:
        print("%-12s %-42s %s" % ("carried over" if known else "to build" if grew else "to judge", j["label"], key)); carried += known; built += grew; judged += not known and not grew
        continue
    if what == "ledger":
        print("%-8s %-42s        accepted by Proving Ground's judge (ledger entry %d, at commit %s); nothing it rests on has changed since" % ("accepted", j["label"], led["seq"], led["goal_commit"][:7]), flush=True)
        carried += 1; ledger += 1
        state["accepted"][key] = {"label": j["label"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "how": "carried over from Proving Ground's ledger, entry %d" % led["seq"]}
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)
        remember(j, rk)
        continue
    if what == "apart":
        print("%-8s %-42s        judged before; statement files changed, and none that it imports" % ("accepted", j["label"]), flush=True); carried += 1; apart += 1
        state["accepted"][key] = {"label": j["label"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "how": "carried over: no statement file it imports has changed"}
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)
        remember(j, rk)
        continue
    if known:
        print("%-8s %-42s        judged before; nothing it depends on has changed" % ("accepted", j["label"]), flush=True); carried += 1; remember(j, rk)
        continue
    if grew and j["solution_module"] in BUILT:
        print("%-8s %-42s        built by this run's build step with the statements as they are, not judged again: the statements only grew at their ends%s" % ("accepted", j["label"], said), flush=True)
        built_here += 1
        state["accepted"][key] = {"label": j["label"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "how": "built by the run's build step after the statements grew"}
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)
        remember(j, rk)
        continue
    if grew:
        t0 = time.time()
        r = subprocess.run(["bash", os.path.join("tools", "build.sh"), j["solution_module"]], capture_output=True, text=True)
        ok = r.returncode == 0; out = r.stdout + r.stderr
        lines = [l for l in out.split("\n") if l.strip()]; tell = next((l for l in lines if l.startswith("error:") or "bwrap" in l), lines[-1] if lines else "")
        print("%-8s %-42s %3.0fs  %s" % ("accepted" if ok else "REFUSED", j["label"], time.time() - t0,
              "built again, not judged again: the statements only grew at their ends" + said if ok else "it no longer builds with the statements as they are: exit %d: %s" % (r.returncode, tell[:120])), flush=True)
        built += 1; bad += not ok
        if ok:
            state["accepted"][key] = {"label": j["label"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "how": "built again after the statements grew"}
            with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)
            remember(j, rk)
        continue
    # judging: begin
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({k: j[k] for k in ("challenge_module", "solution_module", "theorem_names", "permitted_axioms")}, f); cfg = f.name
    t0 = time.time()
    r = subprocess.run(["bash", os.path.join("tools", "build.sh"), "--judge", cfg], capture_output=True, text=True)
    os.unlink(cfg)
    out = r.stdout + r.stderr
    ok = r.returncode == 0 and "Your solution is okay!" in out
    # judging: end
    lines = [l for l in out.split("\n") if l.strip() and not l.startswith("Exporting")]
    tell = next((l for l in lines if l.startswith("error:") or "bwrap" in l), lines[-1] if lines else "")
    print("%-8s %-42s %3.0fs  %s" % ("accepted" if ok else "REFUSED", j["label"], time.time() - t0, "" if ok else "exit %d: %s" % (r.returncode, tell[:120])), flush=True)
    judged += 1; bad += not ok
    if ok and key is not None:
        state["accepted"][key] = {"label": j["label"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        with open(STATE, "w", encoding="utf-8") as f: json.dump(state, f, indent=1)     # after every answer: a run that is stopped keeps what it did
        remember(j, rk)
if PLAN:
    print("%d answers: %d to judge, %d to build, %d carried over" % (len(jobs), judged, built, carried)); sys.exit(0)
print("%d of %d answers accepted: %d judged now, %d built again because the statements only grew, %d carried over from earlier runs%s" % (
    len(jobs) - bad, len(jobs), judged, built, carried, (", %d built by this run's build step and not a second time" % built_here) if BUILT_FILE else "")
    + ("; of those carried over, %d had statement files change that they do not import" % apart if apart else "")
    + ("; of those carried over, %d on the word of Proving Ground's ledger" % ledger if ledger else ""))
sys.exit(1 if bad else 0)
