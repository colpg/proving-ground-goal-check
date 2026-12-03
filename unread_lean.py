#!/usr/bin/env python3
"""unread_lean.py [--goal DIR] [--also DIR ...]      fail when a Lean file of the goal's library is compiled by no step of the check.

A goal's check builds its library by building the library's root module, and Lean builds only what that root imports,
directly or through other modules. A Lean file that lies in the library's directory and that nothing imports is
therefore never compiled, and the check is green all the same. On 2026-12-03 that happened to a new module with a
long proof in it: the green check had not read a line of it.

This reads lakefile.toml for the libraries that have a root module, follows the `import` lines from each root and
from every file of the libraries given by `globs` (challenges, cuts and answers: the check builds each of those
files, so what they import is compiled too), and lists every .lean file under the library's directory that is not
reached. A directory named with --also is left out: a step of its own
builds every module in it (the check's workflow says which). Any other file found is an error: import it from the
library, or move it to a directory that a step builds.

Lean files outside the libraries (under research/ or reference/, say) are counted in a note and are no error: this
tool does not know whether a step of the check reads them.

Reads the repository it stands in; writes nothing. Needs Python 3.11."""
import os, re, sys, tomllib

_goal = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--goal" and i + 1 < len(sys.argv)]
ROOT = os.path.abspath(_goal[0]) if _goal else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # --goal DIR: the goal, when this file does not stand in it
also = [sys.argv[i + 1].rstrip("/") for i, a in enumerate(sys.argv) if a == "--also" and i + 1 < len(sys.argv)]
lake = tomllib.load(open(os.path.join(ROOT, "lakefile.toml"), "rb"))
libs = [l for l in lake.get("lean_lib", []) if "globs" not in l]
globbed = [l["name"] for l in lake.get("lean_lib", []) if "globs" in l]


def imports(path):
    """The modules a file imports: its `import` lines, which stand before any other command."""
    out = []
    text = re.sub(r"/-.*?-/", "", open(path, encoding="utf-8").read(), flags=re.S)
    for line in text.split("\n"):
        line = line.split("--")[0].strip()
        if not line: continue
        if not line.startswith("import "): break
        out += line.split()[1:]
    return out


bad = []
for lib in libs:
    name = lib["name"]; roots = lib.get("roots", [name])
    seen = set(); todo = list(roots)
    for g in globbed:                                               # every challenge, cut and answer is built: what it imports is compiled
        for d, _, files in os.walk(os.path.join(ROOT, g)):
            for f in files:
                if f.endswith(".lean"): todo += [m for m in imports(os.path.join(d, f)) if m == name or m.startswith(name + ".")]
    while todo:
        mod = todo.pop()
        if mod in seen: continue
        path = os.path.join(ROOT, mod.replace(".", "/") + ".lean")
        if not os.path.isfile(path): continue                       # a module of another library or of Lean itself
        seen.add(mod)
        todo += [m for m in imports(path) if m == name or m.startswith(name + ".")]
    for d, _, files in os.walk(os.path.join(ROOT, name)):
        for f in sorted(files):
            if not f.endswith(".lean"): continue
            rel = os.path.relpath(os.path.join(d, f), ROOT)
            if any(rel == a or rel.startswith(a + "/") for a in also): continue
            if rel[:-5].replace("/", ".") not in seen: bad.append(rel)
    print("library %s: %d module(s) reached from %s and from the files of %s" % (name, len(seen), ", ".join(roots), ", ".join(globbed) or "no other library"))
for a in also:
    n = sum(f.endswith(".lean") for _, _, fs in os.walk(os.path.join(ROOT, a)) for f in fs)
    print("left to a step of its own: %s (%d Lean file(s))" % (a, n))
known = tuple(l["name"] + "/" for l in lake.get("lean_lib", [])) + tuple(l["name"] + ".lean" for l in lake.get("lean_lib", []))
loose = []
for d, dirs, files in os.walk(ROOT):
    dirs[:] = [x for x in dirs if x not in (".git", ".lake")]
    for f in files:
        rel = os.path.relpath(os.path.join(d, f), ROOT)
        if f.endswith(".lean") and not rel.startswith(known): loose.append(rel)
if loose: print("note: %d Lean file(s) outside every library, which this tool does not look into: %s" % (len(loose), ", ".join(sorted(loose)[:6]) + (" ..." if len(loose) > 6 else "")))
if bad:
    print("ERROR: %d Lean file(s) of a library are compiled by no step of this check:" % len(bad))
    for b in sorted(bad): print("  " + b)
    print("Import them from the library, or move them to a directory that a step of the check builds.")
    sys.exit(1)
print("every Lean file of the libraries is compiled by some step")
