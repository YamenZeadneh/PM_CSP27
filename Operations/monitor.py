"""Run from an independent host. Only successful, TLS-validated HTTPS probes count.
Append a row every minute; missing expected samples count as unavailable in reporting.
"""
import argparse
import csv
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Amman")

def working_days(value):
    return set(map(int, value.split(",")))

def eligible(moment, days):
    return moment.weekday() in days and 7 <= moment.hour < 16

def probe(url, output, days):
    if not url.startswith("https://"):
        raise SystemExit("Use an HTTPS monitoring URL")
    path = Path(output)
    while True:
        now = datetime.now(ZONE).replace(second=0, microsecond=0)
        if eligible(now, days):
            ok = 0
            started = time.monotonic()
            try:
                with urllib.request.urlopen(url.rstrip("/") + "/healthz", timeout=8) as r:
                    ok = int(r.status == 200 and r.read(256) == b'{"status":"ok"}')
            except Exception:
                pass
            with path.open("a", newline="") as f:
                csv.writer(f).writerow([now.isoformat(), ok, round((time.monotonic()-started)*1000)])
        time.sleep(max(0.2, 60 - time.time() % 60))

def report(output, start, end, days):
    rows = {}
    with Path(output).open(newline="") as f:
        for stamp, ok, _ in csv.reader(f):
            rows[datetime.fromisoformat(stamp).astimezone(ZONE)] = int(ok)
    current = datetime.fromisoformat(start).replace(tzinfo=ZONE)
    stop = datetime.fromisoformat(end).replace(tzinfo=ZONE)
    if stop <= current or stop > datetime.now(ZONE):
        raise SystemExit("Report on a completed interval only")
    expected = success = 0
    while current < stop:
        if eligible(current, days):
            expected += 1
            success += rows.get(current, 0)
        current += timedelta(minutes=1)
    if not expected:
        raise SystemExit("No service minutes in interval")
    availability = 100 * success / expected
    print(f"Expected minutes: {expected}; successful: {success}; availability: {availability:.3f}%")
    return 0 if availability >= 99.5 else 1

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", default="0,1,2,3,6")
    p.add_argument("--output", default="availability.csv")
    sub = p.add_subparsers(dest="command", required=True)
    run = sub.add_parser("probe"); run.add_argument("url")
    rep = sub.add_parser("report"); rep.add_argument("start"); rep.add_argument("end")
    a = p.parse_args()
    if a.command == "probe":
        probe(a.url, a.output, working_days(a.days))
    else:
        raise SystemExit(report(a.output, a.start, a.end, working_days(a.days)))
