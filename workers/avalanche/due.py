#!/usr/bin/env python3
"""Says whether a scheduled run should publish: the newest slot due has no bulletin yet.

python3 workers/avalanche/due.py --committed=<ISO time of bulletin.json's last commit>
"""

import argparse
import datetime
import os
import zoneinfo

UTC = datetime.timezone.utc
HOME = zoneinfo.ZoneInfo("Europe/Bratislava")
MINUTE = 15
# utc hours: winter's afternoon into the evening, summer's three, and japan's morning
WINTER = (14, 15, 16, 17, 18)
SUMMER = (12, 16, 20)
JAPAN = (22, 23)
JAPAN_MONTHS = (12, 1, 2, 3, 4)


def slots(day):
    """The times of `day` (UTC) a bulletin is due, by the season that day is in."""
    noon = datetime.datetime.combine(day, datetime.time(12), tzinfo=UTC)
    hours = WINTER if noon.astimezone(HOME).utcoffset() == datetime.timedelta(hours=1) else SUMMER
    if day.month in JAPAN_MONTHS:
        hours += JAPAN
    return [datetime.datetime.combine(day, datetime.time(h, MINUTE), tzinfo=UTC) for h in hours]


def due_slot(now):
    """The newest slot at or before `now`."""
    days = (now.date() - datetime.timedelta(days=back) for back in range(3))
    return max(slot for day in days for slot in slots(day) if slot <= now)


def should_run(now, committed):
    """True where nothing was committed since the newest slot due."""
    return committed is None or committed < due_slot(now)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--committed", default="", help="empty where there is none")
    args = parser.parse_args()
    now = datetime.datetime.now(UTC)
    committed = datetime.datetime.fromisoformat(args.committed.replace("Z", "+00:00")) if args.committed else None
    run = should_run(now, committed)
    print(f"slot {due_slot(now):%Y-%m-%d %H:%M}Z, last commit {args.committed or 'none'}: run={str(run).lower()}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"run={str(run).lower()}\n")


if __name__ == "__main__":
    main()
