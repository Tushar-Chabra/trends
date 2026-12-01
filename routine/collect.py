#!/usr/bin/env python3
"""Runs ONLY from the main branch on GitHub, each morning before the daily job.

The daily job has no internet access to these sites, so GitHub itself reads the lists, total stars, weekly commits,
releases and (for new repos) older totals, and saves them as ONE data file: routine/collected.json in the data branch.
From the data branch only index.html and history.json are read, as data. No AI, nothing from there is run.

Usage: python3 -I routine/collect.py <folder with the data branch> [--force]
"""
import datetime
import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKFILL_SECONDS = 360


def main():
    spec = importlib.util.spec_from_file_location("tool", os.path.join(ROOT, "routine", "tool.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    data, force = sys.argv[1], "--force" in sys.argv
    for p in ("index.html", "routine/history.json"):
        f = os.path.join(data, p)
        if os.path.islink(f) or (os.path.exists(f) and os.path.getsize(f) > 8_000_000):
            sys.exit("REFUSED: bad file " + p)
    if os.path.islink(os.path.join(data, "routine")):
        sys.exit("REFUSED: bad folder")
    today = tool.today_ist()
    _, _, _, page = tool.read_page(os.path.join(data, "index.html"))
    if page.get("DATA_ISO") == today.isoformat() and not force:
        print("NOTHING TO DO: the data already has", today)
        return
    out_path = os.path.join(data, "routine", "collected.json")
    if os.path.islink(out_path):
        sys.exit("REFUSED: bad file collected.json")
    old = {}
    try:
        old = json.load(open(out_path, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    old = old if isinstance(old, dict) and old.get("day") == today.isoformat() else {}
    if old.get("complete") is True and not force:
        print("ALREADY COLLECTED", today)
        return
    try:
        hist = json.load(open(os.path.join(data, "routine", "history.json"), encoding="utf-8"))["repos"]
    except (OSError, ValueError, KeyError):
        hist = {}
    lists = {}
    for name in ("daily", "weekly", "monthly"):
        rows = tool.parse_trending(tool.get_page(tool.TRENDING + name))
        if rows:
            lists[name] = {"src": "GitHub", "rows": rows, "check": [r[0] for r in rows]}
    year = tool.parse_trendshift(tool.get_page("https://trendshift.io/yearly"))
    ids = {r[0] for v in lists.values() for r in v["rows"]} | set(year or [])
    ids |= {r[0] for v in page.get("L", {}).values() for r in v.get("rows", []) if tool.ID.match(r[0])}
    totals = {}
    for v in lists.values():
        for r in v["rows"]:
            n = tool.to_num(r[2])
            if n:
                totals[r[0]] = int(n)
    need = sorted(i for i in ids if i not in totals)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for rid, n in zip(need, ex.map(tool.total_stars, need)):
            if n:
                totals[rid] = n
    if year and all(i in totals for i in year):
        lists["yearly"] = {"src": "Trendshift", "rows": [[i, str(totals[i]), str(totals[i])] for i in year],
                           "check": year}
    cut = (today - datetime.timedelta(days=tool.WORK_REFRESH)).isoformat()
    need = sorted(i for i in ids if (hist.get(i, {}).get("wu") or "") <= cut)
    work = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for rid, v in zip(need, ex.map(tool.repo_work, need)):
            if v[0] or v[1] is not None:
                work[rid] = v
    back, deadline = {}, time.time() + BACKFILL_SECONDS
    for rid in sorted(i for i in ids if len(hist.get(i, {}).get("t", {})) < 3):
        if time.time() > deadline:
            break
        got = tool.saved_totals(rid, deadline)
        if got:
            back[rid] = got
    res = {"day": today.isoformat(), "complete": len(lists) == 4, "lists": lists, "totals": totals, "work": work,
           "backfill": back}
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    print("COLLECTED", today, "| lists", ", ".join(lists) or "none", "| totals", len(totals), "of", len(ids),
          "| work", len(work), "of", len(need), "| backfill", len(back))


if __name__ == "__main__":
    main()
