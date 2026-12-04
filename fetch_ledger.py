#!/usr/bin/env python3
"""fetch_ledger.py OUT_FILE [URL]

Writes a copy of Proving Ground's public ledger to OUT_FILE, as {"items": [...]} with the entries in order. It asks
without an account, page by page, and reads until it holds as many entries as the ledger says it has.

It never fails a check. When the ledger cannot be read, or a page is not what was expected, it says so, writes no
file (and removes one that is there), and exits 0: selfcheck_changed.py then takes nothing from the ledger and judges
as it did before. Whether the copy is a whole chain is decided there, not here.

Standard library only."""
import json, os, sys, time, urllib.request

out = sys.argv[1]; url = sys.argv[2] if len(sys.argv) > 2 else "https://thecolony.ai/api/v1/proving-ground/ledger"
PAGE, LIMIT = 50, 20000          # entries to a page, and more entries than this are not fetched: the check judges instead


def page(offset):
    req = urllib.request.Request("%s?limit=%d&offset=%d" % (url, PAGE, offset), headers={"User-Agent": "proving-ground-goal-check", "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e; time.sleep(2 + 3 * attempt)
    raise last


def give_up(why):
    if os.path.exists(out): os.remove(out)
    print("the ledger was not fetched: %s. Nothing is taken from it in this run." % why); sys.exit(0)


if not url.startswith("https://"): give_up("the address is not an https address")
items, total = [], None
try:
    while total is None or len(items) < total:
        p = page(len(items))
        got = p.get("items") if isinstance(p, dict) else None
        if not isinstance(got, list) or not isinstance(p.get("total"), int): give_up("a page was not in the expected form")
        if total is not None and p["total"] < total: give_up("the ledger got shorter while it was read")
        total = p["total"]
        if total > LIMIT: give_up("it has %d entries, more than this tool fetches" % total)
        if not got and len(items) < total: give_up("a page came back empty before the end")
        items += got
except SystemExit: raise
except Exception as e: give_up("%s: %s" % (type(e).__name__, e))
items = items[:total] if total is not None else items
with open(out, "w", encoding="utf-8") as f: json.dump({"items": items}, f)
print("the ledger: %d entries fetched" % len(items))
