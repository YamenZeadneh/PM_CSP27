"""Run from an independent host. Only successful, TLS-validated HTTPS probes count.
Append a row every minute; missing expected samples count as unavailable in reporting.
"""
import argparse
import csv
import json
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

def probe(url, output, days, once=False):
    if not url.startswith("https://"):
        raise SystemExit("Use an HTTPS monitoring URL")
    path = Path(output)
    while True:
        now = datetime.now(ZONE).replace(second=0, microsecond=0)
        if eligible(now, days) or once:
            ok = 0
            started = time.monotonic()
            try:
                with urllib.request.urlopen(url.rstrip("/") + "/healthz", timeout=8) as r:
                    ok = int(r.geturl().startswith("https://") and r.status == 200
                             and json.loads(r.read(256)) == {"status": "ok"})
            except Exception:
                pass
            with path.open("a", newline="") as f:
                csv.writer(f).writerow([now.isoformat(), ok, round((time.monotonic()-started)*1000)])
            if once:
                return 0 if ok else 1
        time.sleep(max(0.2, 60 - time.time() % 60))

def report(output, start, end, days):
    rows = {}
    if Path(output).is_file():
        with Path(output).open(newline="") as f:
            for stamp, ok, _ in csv.reader(f):
                if ok not in {"0", "1"}:
                    raise ValueError("Invalid probe status in availability log")
                minute = datetime.fromisoformat(stamp).astimezone(ZONE)
                rows[minute] = min(rows.get(minute, 1), int(ok))
    def report_time(value):
        dt = datetime.fromisoformat(value)
        if dt.second or dt.microsecond:
            raise ValueError("Report boundaries must use whole minutes")
        return dt.astimezone(ZONE) if dt.tzinfo else dt.replace(tzinfo=ZONE)
    current = report_time(start)
    stop = report_time(end)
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
    run.add_argument("--once", action="store_true", help="Record a single diagnostic sample, including outside service hours")
    rep = sub.add_parser("report"); rep.add_argument("start"); rep.add_argument("end")
    rep.add_argument('--save', type=Path, help='Write the completed report to this file')
    a = p.parse_args()
    if a.command == "probe":
        raise SystemExit(probe(a.url, a.output, working_days(a.days), a.once))
    else:
        if a.save:
            from contextlib import redirect_stdout
            with a.save.open("w", encoding="utf-8") as result, redirect_stdout(result):
                code = report(a.output, a.start, a.end, working_days(a.days))
        else:
            code = report(a.output, a.start, a.end, working_days(a.days))
        raise SystemExit(code)
