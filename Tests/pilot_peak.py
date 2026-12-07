"""Measure the Desktop release over loopback HTTPS with 500 synthetic users.

Run with --rehearsal for a single compressed minute, or --lunch YYYY-MM-DD before
11:30 Amman time for the full hour. Every run owns its PostgreSQL cluster and TLS key.
"""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack
from datetime import date, datetime, time as wall_time, timedelta
import json
import math
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import create_engine
from sqlmodel import SQLModel

import load_benchmark as fixture

ZONE = ZoneInfo("Asia/Amman")
USERS = 500


def loopback_port():
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        return reservation.getsockname()[1]


def stop_app(app):
    app.terminate()
    try:
        app.wait(8)
    except subprocess.TimeoutExpired:
        app.kill()
        app.wait()


async def measure(base, tls, items, minutes, first_slot):
    samples = {"menu": [], "orders": []}
    statuses = {name: Counter() for name in samples}
    limits = httpx.Limits(max_connections=USERS, max_keepalive_connections=USERS, keepalive_expiry=65)
    async with httpx.AsyncClient(base_url=base, verify=tls, trust_env=False, limits=limits, timeout=15) as client:
        async def request(route, user, payload=None):
            headers = fixture.H(f"bench{1500 + user}@uni.edu")
            started = time.perf_counter()
            try:
                if payload is None:
                    response = await client.get("/menu", headers=headers)
                else:
                    response = await client.post("/orders", headers=headers, json=payload)
                status = str(response.status_code)
            except httpx.HTTPError as exc:
                status = type(exc).__name__
            samples[route].append(time.perf_counter() - started)
            statuses[route][status] += 1

        origin = time.monotonic()
        async def visit(user):
            # One menu view per user per minute, evenly phased. Each customer orders
            # once in the hour. At most 20 customers request each future pickup slot.
            for minute in range(minutes):
                due = origin + minute * 60 + user * 60 / USERS
                await asyncio.sleep(max(0, due - time.monotonic()))
                await request("menu", user)
                if minute == user % minutes:
                    slot = first_slot + timedelta(minutes=(user // 20) * 15)
                    await request("orders", user, {"slot_start": slot.isoformat(), "lines": [
                        {"item_id": items[user % len(items)], "quantity": 1}
                    ]})
        await asyncio.gather(*(visit(user) for user in range(USERS)))
    result = {}
    for route, times in samples.items():
        expected = USERS * minutes if route == "menu" else USERS
        code = "200" if route == "menu" else "201"
        p95 = sorted(times)[math.ceil(len(times) * 0.95) - 1]
        result[route] = {"requests": len(times), "status_counts": dict(statuses[route]),
                         "p95_seconds": round(p95, 4), "under_one_second": sum(t < 1 for t in times),
                         "passed": statuses[route][code] == expected and p95 < 1}
    return result


def run(args):
    minutes = 1 if args.rehearsal else 60
    planned = None if args.rehearsal else datetime.combine(args.lunch, wall_time(11, 30), ZONE)
    if planned and not 0 < (planned - datetime.now(ZONE)).total_seconds() <= 900:
        raise RuntimeError("Start in the 15 minutes before the scheduled lunch window")
    with tempfile.TemporaryDirectory(prefix="cafequick-peak-") as temporary, ExitStack() as cleanup:
        work = Path(temporary)
        key, cert = work / "key.pem", work / "cert.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-out", str(cert), "-keyout", str(key)], check=True, stderr=subprocess.DEVNULL)
        tls = ssl.create_default_context(cafile=str(cert))
        password = secrets.token_hex(32)
        password_file = work / "pg-password"
        password_file.write_text(password)
        cluster = work / "cluster"
        def pg(command, *arguments):
            subprocess.run([str(args.postgres_bin / command), *map(str, arguments)], check=True,
                           stdout=subprocess.DEVNULL)
        pg("initdb", "-D", cluster, "-A", "scram-sha-256", "-U", "cqtest", "--encoding=UTF8",
           "--pwfile", password_file)
        password_file.unlink()
        port = loopback_port()
        pg("pg_ctl", "-D", cluster, "-l", work / "postgres.log", "-o", f"-h 127.0.0.1 -p {port}", "-w", "start")
        cleanup.callback(pg, "pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop")
        db_url = f"postgresql+psycopg://cqtest:{password}@127.0.0.1:{port}/postgres"
        engine = create_engine(db_url)
        cleanup.callback(engine.dispose)
        SQLModel.metadata.create_all(engine)
        items = fixture.seed(engine)
        port = loopback_port()
        base = f"https://127.0.0.1:{port}"
        os.environ["SESSION_SECRET"] = secrets.token_urlsafe(48)
        env = {**os.environ, "DATABASE_URL": db_url, "PUBLIC_BASE_URL": base,
               "CAFEQUICK_LOCAL_HTTP": "0", "CAFEQUICK_DEMO_MENU": "0",
               "OIDC_ISSUER": "https://identity.example.invalid/realms/cafequick"}
        log = cleanup.enter_context((work/"app.log").open("w"))
        app = subprocess.Popen([sys.executable, "-m", "uvicorn", "Backend.main:app", "--host",
                                "127.0.0.1", "--port", str(port), "--ssl-keyfile", str(key),
                                "--ssl-certfile", str(cert), "--timeout-keep-alive", "65", "--no-access-log"],
                               cwd=fixture.ROOT, env=env, stdout=log, stderr=log)
        cleanup.callback(stop_app, app)
        with httpx.Client(verify=tls, trust_env=False, timeout=2) as probe:
            for _ in range(100):
                if app.poll() is not None:
                    raise RuntimeError("Local test server exited during startup")
                try:
                    if probe.get(base + "/healthz").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("Local test server failed readiness")
        if planned:
            delay = (planned - datetime.now(ZONE)).total_seconds()
            if delay < 0:
                raise RuntimeError("Preparation missed the lunch window")
            time.sleep(delay)
        start = datetime.now(ZONE)
        first_slot = datetime.combine(start.date() + timedelta(days=1), wall_time(8))
        while first_slot.weekday() not in fixture.main.WORKING_DAYS:
            first_slot += timedelta(days=1)
        results = asyncio.run(measure(base, tls, items, minutes, first_slot))
        fixture.check_writes(engine)
        return {"environment": "isolated Desktop HTTPS and PostgreSQL; synthetic authenticated sessions",
                "mode": "one-minute rehearsal" if args.rehearsal else "lunch hour",
                "start": start.isoformat(), "finish": datetime.now(ZONE).isoformat(),
                "concurrent_users": USERS, "routes": results, "ledger_and_stock": "passed",
                "passed": all(r["passed"] for r in results.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rehearsal", action="store_true")
    mode.add_argument("--lunch", type=date.fromisoformat)
    parser.add_argument("--postgres-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run(args)
    except Exception as exc:
        # Logs can be shared in coursework. Never serialize connection strings.
        report = {"passed": False, "stage_error": type(exc).__name__}
        args.output.write_text(json.dumps(report, indent=2))
        raise
    args.output.write_text(json.dumps(report, indent=2))
    sys.exit(0 if report["passed"] else 1)
