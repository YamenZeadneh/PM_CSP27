"""Disposable, reproducible 500-client menu/order benchmark on PostgreSQL.

Run only against a disposable PostgreSQL server; creates and removes a unique schema.
This is an in-process ASGI benchmark, not a hosted, sustained lunch-hour test.
"""
import asyncio
import math
import time
import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "Database"))
os.environ["SESSION_SECRET"] = "disposable-local-benchmark-secret-only"
os.environ["CAFEQUICK_LOCAL_HTTP"] = "1"
os.environ["PUBLIC_BASE_URL"] = "http://localhost:8000"
os.environ["OIDC_ISSUER"] = "http://localhost:8080/realms/cafequick"

import httpx
from sqlalchemy import text
from sqlmodel import create_engine, Session, SQLModel
from Backend import main
from cafequick_db import User, Wallet, WalletTransaction, MenuItem, Order, OrderLine, OrderState, TxKind
from base64 import b64encode
import json
from itsdangerous import TimestampSigner

def H(email):
    payload = b64encode(json.dumps({"email": email, "expires": int(time.time()) + 1800}).encode())
    return {"Cookie": "cq_session=" + TimestampSigner(os.environ["SESSION_SECRET"]).sign(payload).decode(),
            "X-CafeQuick-Request": "1"}

START = datetime(2026, 11, 9, 11, 30)

class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return START

def seed(engine):
    with Session(engine) as db:
        users = [User(name=f"Student {i}", email=f"bench{i}@uni.edu") for i in range(3000)]
        items = [MenuItem(name=f"Item {i}", price=1000, stock=1000, tags="test") for i in range(40)]
        db.add_all(users + items); db.flush()
        wallets = [Wallet(user_id=u.id, balance=10000 - (1000 if i < 1500 else 0)) for i,u in enumerate(users)]
        db.add_all(wallets); db.flush()
        db.add_all([WalletTransaction(wallet_id=w.id, amount=10000, kind=TxKind.topup) for w in wallets])
        orders = []
        # 1,500 historical orders across three service days, respecting 20/slot.
        for i in range(1500):
            day = START.replace(hour=8,minute=0) - timedelta(days=[1,4,5][i//500])
            s = day + timedelta(minutes=(i%500//20)*15)
            orders.append(Order(customer_id=users[i].id, slot_start=s, state=OrderState.collected, total=1000))
        db.add_all(orders); db.flush()
        db.add_all([OrderLine(order_id=o.id,item_id=items[i%40].id,quantity=1,price=1000) for i,o in enumerate(orders)])
        db.add_all([WalletTransaction(wallet_id=wallets[i].id, amount=-1000, kind=TxKind.payment, reference=f"order:{o.id}") for i,o in enumerate(orders)])
        db.commit()
        return [i.id for i in items]

async def burst(client, route, item_ids):
    async def one(i):
        headers = H(f"bench{i+1500}@uni.edu")
        started = time.perf_counter()
        if route == "menu":
            response = await client.get("/menu", headers=headers)
        else:
            # 12+ slots today and 28 tomorrow, with <=20 per slot.
            n = i // 20
            s = START.replace(hour=12, minute=0) + timedelta(minutes=n*15) if n < 12 else START.replace(hour=8,minute=0) + timedelta(days=1, minutes=(n-12)*15)
            response = await client.post("/orders", headers=headers, json={"slot_start": s.isoformat(),
                "lines":[{"item_id":item_ids[i%40],"quantity":1}]})
        return response.status_code, time.perf_counter()-started
    rows = await asyncio.gather(*(one(i) for i in range(500)))
    times = sorted(t for _,t in rows)
    codes = Counter(code for code,_ in rows)
    p95 = times[math.ceil(len(times)*.95)-1]
    under = sum(t < 1 for t in times)
    print(f"{route}: 500 requests; statuses={dict(codes)}; under_1s={under}; p95={p95:.3f}s")
    return under >= 475 and codes.get(200 if route == "menu" else 201,0)==500

async def run(items):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
        menu = await burst(client,"menu",items)
        order = await burst(client,"orders",items)
        return menu and order

def check_writes(engine):
    """Check the committed effects of all 500 successful orders outside the timer."""
    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT (SELECT count(*) FROM "order" WHERE state = 'placed') AS orders,
                   (SELECT count(*) FROM orderline l JOIN "order" o ON o.id = l.order_id
                    WHERE o.state = 'placed') AS lines,
                   (SELECT count(*) FROM wallettransaction WHERE kind = 'payment') AS payments,
                   (SELECT sum(stock) FROM menuitem) AS remaining_stock,
                   (SELECT count(*) FROM auditentry WHERE action = 'ORDER_PLACED') AS audit_rows,
                   (SELECT count(*) FROM (
                       SELECT w.id FROM wallet w LEFT JOIN wallettransaction t ON t.wallet_id = w.id
                       GROUP BY w.id, w.balance HAVING w.balance <> coalesce(sum(t.amount), 0)
                   ) mismatches) AS inconsistent_wallets
        """)).one()
    expected = (500, 500, 2000, 39500, 500, 0)
    if tuple(result) != expected:
        raise AssertionError(f"Committed order effects differ from fixture: {result._mapping}")
    print("Post-burst orders, lines, payments, stock, audits and wallet reconciliation: PASS")


if __name__ == "__main__":
    url = os.environ["CAFEQUICK_TEST_POSTGRES_URL"]
    schema = "cafequick_bench_" + uuid4().hex
    engine = create_engine(url, connect_args={"options":f"-csearch_path={schema}"}, pool_size=20, max_overflow=20)
    try:
        with engine.begin() as conn: conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        SQLModel.metadata.create_all(engine)
        main.engine=engine; main.datetime=Clock
        passed = asyncio.run(run(seed(engine)))
        check_writes(engine)
        print("LOCAL PERFORMANCE TARGET:", "PASS" if passed else "FAIL")
        raise SystemExit(0 if passed else 1)
    finally:
        with engine.begin() as conn: conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
