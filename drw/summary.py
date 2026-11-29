"""Resumen en texto del agregado con la caché de enlaces.

    python3 -m drw.summary [snapshot] [caché]
"""
import json
import os
import sys

from .aggregate import aggregate, totals

COLS = ("models", "prices_specific_pct", "prices_lands_generic_pct", "prices_shown_pct",
        "broken_any_pct", "prices_checked_pct")


def main(argv):
    snap = argv[0] if argv else "data/snapshot.json"
    cache_path = argv[1] if len(argv) > 1 else "data/linkcheck.json"
    with open(snap, encoding="utf-8") as f:
        records = json.load(f)["records"]
    lc = None
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            lc = json.load(f)["checked"]
    t = totals(records, lc)
    print("TOTAL", {k: t.get(k) for k in COLS}, t.get("prices_content"))
    for b in aggregate(records, lc):
        if b["ranked"] and b["models"] >= 40:
            print(f"{b['brand'][:22]:<22}", " ".join(f"{b.get(k, '-')!s:>6}" for k in COLS),
                  b.get("prices_content"))


if __name__ == "__main__":
    main(sys.argv[1:])
