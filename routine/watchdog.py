"""Watchdog check: compares the live page date, the data branch date and today (India time).

Usage: python3 -I routine/watchdog.py <main index.html> <data index.html> [--now YYYY-MM-DDTHH:MM]
Prints only safe KEY=VALUE lines (they go into GITHUB_ENV):
  RESULT=OK     the page shows today
  RESULT=PULL   the page is old, today's data is ready: run "Pull daily data" again
  RESULT=ALERT  today's data is missing or unreadable: tell the owner
"""
import datetime as dt
import json
import re
import sys

OPEN = '<script type="application/json" id="radar-data">'
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LATE_HOUR = 12


def page_day(path):
    """DATA_ISO of a page, or 'unreadable'. Never returns anything but a date or 'unreadable'."""
    try:
        t = open(path, encoding="utf-8").read()
        if t.count(OPEN) != 1:
            return "unreadable"
        s = t.find(OPEN) + len(OPEN)
        e = t.find("</script>", s)
        d = json.loads(t[s:e])
        iso = str(d.get("DATA_ISO", "")) if isinstance(d, dict) else ""
        dt.date.fromisoformat(iso)
        return iso if DAY.match(iso) else "unreadable"
    except (OSError, ValueError, TypeError):
        return "unreadable"


def decide(page, data, today):
    # ISO dates compare as text; a page already on a newer day is fine too.
    if page != "unreadable" and page >= today:
        return "OK"
    if data != "unreadable" and data >= today:
        return "PULL"
    return "ALERT"


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    now = dt.datetime.now(IST)
    if "--now" in argv:
        now = dt.datetime.fromisoformat(argv[argv.index("--now") + 1]).replace(tzinfo=IST)
        args = [a for a in args if a != argv[argv.index("--now") + 1]]
    if len(args) != 2:
        print("usage: watchdog.py <main index.html> <data index.html>", file=sys.stderr)
        return 2
    # The first check is 13:17 India time. A run before LATE_HOUR is yesterday's check that GitHub
    # started hours late (seen 6 + 7 Dec: the 22:17 check ran at 00:23 and 02:32). Today's data is not
    # due yet then, so it checks yesterday's day instead of raising a false alarm.
    if now.hour < LATE_HOUR:
        now = (now - dt.timedelta(days=1)).replace(hour=23, minute=59)
    today = now.date().isoformat()
    page, data = page_day(args[0]), page_day(args[1])
    print(f"PAGE_DAY={page}")
    print(f"DATA_DAY={data}")
    print(f"TODAY={today}")
    print(f"HOUR={now.hour}")
    print(f"RESULT={decide(page, data, today)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
