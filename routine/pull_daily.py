#!/usr/bin/env python3
"""Runs ONLY from the main branch on GitHub, never in the daily job.

Takes the DATA of the day from the data branch, checks it with the main branch's own rules, and writes it into
the main branch's own page design. Nothing from the data branch is ever run. Design, scripts, guard and old
archive days can not be changed from the data branch.

Usage: python3 -I routine/pull_daily.py <folder with the data branch>
Prints NOTHING NEW, REFUSED (exit 1) or READY <date>.
"""
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1_500_000
KEYS = {"R", "L", "TAKE", "DATA_DATE", "DATA_ISO", "EN", "PENDING", "HIST", "TAKE_ISO"}
LIMITS = {"kya": 1200, "bani": 2000, "need": 2000, "job": 300, "kahan": 800, "rn": 2000, "type": 300}


def load_tool():
    spec = importlib.util.spec_from_file_location("tool", os.path.join(ROOT, "routine", "tool.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def refuse(msgs):
    print("REFUSED (the old page stays live):")
    for m in sorted(set(msgs))[:40]:
        print(" -", m)
    sys.exit(1)


def shape_errors(d):
    """The exact shape, so a missing or wrong part can never reach the checks or the page."""
    err = []
    if not isinstance(d, dict):
        return ["data is not an object"]
    if set(d) - KEYS:
        err.append("unknown parts: " + ", ".join(sorted(set(d) - KEYS))[:100])
    for k, kind in (("R", dict), ("L", dict), ("TAKE", list), ("EN", dict), ("HIST", dict),
                    ("DATA_ISO", str), ("DATA_DATE", str)):
        if not isinstance(d.get(k), kind):
            err.append("missing or wrong part: " + k)
    if err:
        return err
    if not isinstance(d["EN"].get("R"), dict) or not isinstance(d["EN"].get("TAKE"), list):
        return ["EN part is wrong"]
    if set(d["EN"]) - {"R", "TAKE", "ISO"}:
        err.append("unknown parts in EN")
    if not isinstance(d.get("PENDING", []), list) or not all(isinstance(x, str) for x in d.get("PENDING", [])):
        err.append("PENDING is wrong")
    if "TAKE_ISO" in d and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(d["TAKE_ISO"])):
        err.append("TAKE_ISO is wrong")
    if set(d["L"]) != {"daily", "weekly", "monthly", "yearly"}:
        err.append("the 4 lists are not complete")
    for n, lst in d["L"].items():
        if not isinstance(lst, dict) or set(lst) != {"lbl", "src", "upd", "rows"} or not isinstance(lst["rows"], list):
            err.append("list is wrong: " + str(n)[:20])
            continue
        if not 5 <= len(lst["rows"]) <= 10:
            err.append(f"list {n} has {len(lst['rows'])} rows")
        for row in lst["rows"]:
            if not (isinstance(row, list) and len(row) == 2 and isinstance(row[0], str)
                    and (row[1] is None or isinstance(row[1], str))):
                err.append("bad row in list " + str(n)[:20])
    if len(d["R"]) > 45:
        err.append("too many repos")
    for part, fields in ((d["R"], None), (d["EN"]["R"], None)):
        for rid, e in part.items():
            if not isinstance(e, dict):
                err.append("bad repo entry")
                continue
            for f, v in e.items():
                if f in ("plat", "win", "and"):
                    if not (isinstance(v, list) and len(v) <= 12
                            and all(isinstance(x, str) and len(x) <= 1500 for x in v)):
                        err.append(f"{rid[:60]}: bad {f}")
                elif f == "lang":
                    if not (isinstance(v, list) and len(v) <= 6 and all(
                            isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and len(x[0]) <= 40
                            and type(x[1]) in (int, float) and 0 <= x[1] <= 100 for x in v)):
                        err.append(f"{rid[:60]}: bad lang")
                elif not isinstance(v, str) or len(v) > LIMITS.get(f, 20):
                    err.append(f"{rid[:60]}: bad or too long {f}")
    for tk in d["TAKE"] + d["EN"]["TAKE"]:
        if not isinstance(tk, str) or len(tk) > 900:
            err.append("bad or too long TAKE")
        elif re.search(r"https?:|www\.", tk, re.I):
            err.append("link in TAKE")
    for rid, one in d["HIST"].items():
        if not isinstance(one, dict) or not all(isinstance(one.get(k, []), list) for k in ("t", "c", "r")) \
                or not isinstance(one.get("k", {}), dict) or any(len(one.get(k, [])) > 400 for k in ("t", "c", "r")):
            err.append("bad HIST for " + str(rid)[:60])
    return err


def link_errors(d):
    """Text fields must not carry links. Install steps may, only inside `commands` or to known download sites."""
    err = []
    for part in (d["R"], d["EN"]["R"]):
        for rid, e in part.items():
            for f, v in e.items():
                for s in (v if isinstance(v, list) and f != "lang" else [v] if isinstance(v, str) else []):
                    if f in ("win", "and"):
                        s = re.sub(r"`[^`]*`", "", s)
                    if re.search(r"javascript:|data:text", s, re.I):
                        err.append(f"{rid[:60]}: active link in {f}")
    return err


def main():
    if len(sys.argv) != 2:
        refuse(["usage: pull_daily.py <data branch folder>"])
    src = os.path.join(sys.argv[1], "index.html")
    if os.path.islink(src) or not os.path.isfile(src) or os.path.getsize(src) > MAX_BYTES:
        refuse(["index.html in the data branch is missing, a link, or too big"])
    tool = load_tool()
    page, a, b, cur = tool.read_page()
    try:
        text = open(src, encoding="utf-8").read()
        if text.count(tool.OPEN) != 1:
            refuse(["data block missing or repeated"])
        s = text.index(tool.OPEN) + len(tool.OPEN)
        block = text[s:text.index("</script>", s)]
        if "<" in block:
            refuse(["raw < inside the data block"])
        d = json.loads(block, parse_constant=lambda x: refuse(["bad number in data"]))
    except (ValueError, UnicodeDecodeError, RecursionError):
        refuse(["data block can not be read"])
    iso, today = str(d.get("DATA_ISO", "") if isinstance(d, dict) else ""), tool.today_ist().isoformat()
    if iso == cur.get("DATA_ISO"):
        print("NOTHING NEW: the page already shows", iso)
        return
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", iso) or not cur.get("DATA_ISO", "") < iso <= today:
        refuse([f"date {iso[:12]} is not between {cur.get('DATA_ISO')} and {today}"])
    day = datetime.date.fromisoformat(iso)
    err = shape_errors(d)
    if err:
        refuse(err)
    if d["DATA_DATE"] != f"{day.day} {tool.MONTHS[day.month - 1]} {day.year}":
        refuse(["DATA_DATE does not match DATA_ISO"])
    if d.get("TAKE_ISO", "") > iso or any(x["upd"] > iso for x in d["L"].values()):
        refuse(["a date is in the future"])
    try:
        bad, warn = tool.validate(d, list(d["L"]))
    except Exception as ex:  # any surprise = do not publish
        refuse(["check could not run: " + type(ex).__name__])
    bad += link_errors(d)
    if bad:
        refuse(bad)
    new = page[:a] + tool.block_text(d) + page[b:]
    work = os.environ.get("RUNNER_TEMP") or os.path.join(os.path.dirname(ROOT), "pull-work")
    os.makedirs(work, exist_ok=True)
    tmp = os.path.join(work, "new_index.html")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    guard = tool.run_page_guard(tmp, tool.PAGE, "Daily update " + iso)
    if "PAGE GUARD PASSED" not in guard:
        refuse(["page guard: " + guard[:400]])
    with open(tool.PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "routine", "snapshot.py"), "today"],
                       capture_output=True, text=True)
    if p.returncode:
        refuse(["snapshot failed"])
    for w in warn:
        print("WARN:", w)
    print("READY", iso)


if __name__ == "__main__":
    main()
