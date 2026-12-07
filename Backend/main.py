import secrets
import os
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, date          # date is used by GET /slots
from pathlib import Path
from typing import Optional                              # optional query/body fields
from fastapi import FastAPI, Depends, HTTPException, Request, Query, Response   # Query is used by GET /audit
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, NaiveDatetime, model_validator
from sqlalchemy import select, func, text      # CHANGED: text added (PostgreSQL advisory lock in place_order)
from sqlalchemy.orm import Session
from apscheduler.schedulers.background import BackgroundScheduler   # runs the uncollected job (pip install apscheduler)

# Add the ../Database folder to Python's import path so "cafequick_db" can be found.
# CHANGED: the duplicated sys.path / import block that used to sit below the models is removed;
# this single block already imports engine and User.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Database"))

from cafequick_db import (engine, User, MenuItem, Wallet, WalletTransaction, Order, OrderLine,
                          OrderState, TxKind, AuditEntry, Role, Strike)
from Backend.auth import authenticated_user_query, install_auth, revocation_key, session_email
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError):
    # Keep field-level errors without serializing submitted values or exception context.
    errors = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})

# SQLite ignores SELECT ... FOR UPDATE. Serialize related writes in one process.
_sqlite_order_lock = threading.RLock()
WORKING_DAYS = frozenset(int(d) for d in os.environ.get("CAFEQUICK_WORKING_DAYS", "0,1,2,3,6").split(","))
if not WORKING_DAYS or not WORKING_DAYS <= set(range(7)):
    raise RuntimeError("CAFEQUICK_WORKING_DAYS must contain weekdays 0–6")
MAX_ITEMS = 5
SLOT_CAPACITY = 20
PICKUP_GRACE_MINUTES = 35
PICKUP_MAX_FAILURES = 5
PICKUP_RETRY_MINUTES = 5

@contextmanager
def business_transaction(db: Session, slot=None):
    """PostgreSQL placements share a write gate, then lock their slot and rows.
    Other mutations hold the gate exclusively, preserving cross-operation safety.
    SQLite uses a process-local mutex. Measure actual throughput before release."""
    if db.get_bind().dialect.name == "sqlite":
        with _sqlite_order_lock, db.begin():
            yield
    else:
        with db.begin():
            if db.get_bind().dialect.name == "postgresql":
                if slot is None:
                    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 270027})
                else:
                    key = slot.toordinal() * 96 + slot.hour * 4 + slot.minute // 15
                    # Acquire the global gate first, then the slot lock in the same
                    # round trip. The next statement sees the committed slot state.
                    db.execute(text("""
                        WITH gate AS MATERIALIZED (SELECT pg_advisory_xact_lock_shared(:ns))
                        SELECT pg_advisory_xact_lock(:ns, :slot) FROM gate
                    """),
                               {"ns": 270027, "slot": key})
            yield


class LineIn(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=5)      # CHANGED: le=5 matches the DB CHECK qty_1_to_5 (6 used to give a 500)

class OrderIn(BaseModel):
    slot_start: NaiveDatetime
    lines: list[LineIn] = Field(min_length=1, max_length=MAX_ITEMS)

    @model_validator(mode="after")
    def validate_cart(self):
        if sum(line.quantity for line in self.lines) > MAX_ITEMS:
            raise ValueError("An order can contain at most five items in total")
        if len({line.item_id for line in self.lines}) != len(self.lines):
            raise ValueError("Combine duplicate menu items into one order line")
        return self


def get_db():
    # One session per request. FastAPI runs the code after `yield` when the request ends,
    # so the session is always closed, even if the endpoint raised an error.
    # expire_on_commit=False: after current_user commits (see below), the loaded `user`
    # keeps its attributes instead of being refreshed, which would start a new transaction.
    db = Session(engine, expire_on_commit=False)
    try:
        yield db
    finally:
        db.close()


def current_user(request: Request, db: Session = Depends(get_db)):
    user = db.scalar(authenticated_user_query(request))
    if not user:
        raise HTTPException(401, "Unknown user")
    # Close the read transaction before endpoints begin their write transaction.
    db.commit()
    return user


# ======================================================================================
# (FR-01 / NFR-03): role check dependency.
# Usage:  user=Depends(require_role(Role.kitchen))
# It builds on current_user, so the 401 checks still run first; this only adds the 403.
# ======================================================================================
def require_role(*roles: Role):
    def checker(user=Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Your role is not allowed to do this")
        return user
    return checker


# (FR-16): one-line helper so every endpoint writes its audit row the same way.
# Must be called INSIDE a `with db.begin()` block so the audit row commits with the action.
# CHANGED: actor_id may be None = action done by the system (the scheduled job), not by a person.
def _audit(db: Session, actor_id: Optional[int], action: str, target: str):
    db.add(AuditEntry(actor_id=actor_id, action=action, target=target))


# PostgreSQL applies the same business rules in a set-based transaction to avoid
# a network round trip per stock, ledger, order line and audit write at lunch.
_PG_ORDER = text(Path(__file__).with_name("place_order.sql").read_text(encoding="utf-8"))
_PG_ORDER_ERRORS = {
    "unknown": (401, "Unknown user"), "role": (403, "Your role is not allowed to do this"),
    "day": (422, "Cafeteria is closed on this day"), "time": (422, "Invalid pickup slot or lead time"),
    "blocked": (403, "Ordering is blocked"), "full": (409, "Slot is full"),
    "duplicate": (409, "You already have an order in this slot"),
    "stock": (409, "Item unavailable"), "funds": (402, "Insufficient balance"),
}


def postgres_order(body, request):
    email = session_email(request)
    slot = body.slot_start
    with Session(engine) as db, business_transaction(db, slot=slot):
        now = datetime.now()
        row = db.execute(_PG_ORDER, {
            "email": email, "session_key": revocation_key(request), "slot": slot,
            "earliest": now + timedelta(minutes=20), "now": now,
            "working_day": slot.weekday() in WORKING_DAYS,
            "valid_time": 8 <= slot.hour < 15 and slot.minute % 15 == 0 and not (slot.second or slot.microsecond),
            "capacity": SLOT_CAPACITY, "items": [line.item_id for line in body.lines],
            "quantities": [line.quantity for line in body.lines], "code": f"{secrets.randbelow(10000):04d}",
        }).one()
        if row.error:
            raise HTTPException(*_PG_ORDER_ERRORS[row.error])
    return {"status": "placed", "order_id": row.id, "total": row.total}


@app.post("/orders", status_code=201)
# only customers can place orders (FR-01)
def place_order(body: OrderIn, request: Request):
    # Authenticate inside the same transaction that checks the current block and role.
    # The shared write gate, slot lock and sorted row locks protect the entire order.
    s = body.slot_start
    if engine.dialect.name == 'postgresql':
        return postgres_order(body, request)
    query = authenticated_user_query(request)
    with Session(engine, expire_on_commit=False) as db, business_transaction(db, slot=s):
        user = db.scalar(query.with_for_update())
        if user is None:
            raise HTTPException(401, "Unknown user")
        if user.role != Role.customer:
            raise HTTPException(403, "Your role is not allowed to do this")
        if s.weekday() not in WORKING_DAYS:
            raise HTTPException(422, "Cafeteria is closed on this day")
        if s.minute % 15 != 0 or s.second != 0 or s.microsecond != 0 or not (8 <= s.hour < 15):
            raise HTTPException(422, "Invalid pickup slot")
        now = datetime.now()
        if s < now + timedelta(minutes=20):
            raise HTTPException(422, "Slot starts in less than 20 minutes")
        if user.blocked_until and user.blocked_until > now:
            raise HTTPException(403, "Ordering is blocked until " + user.blocked_until.isoformat())
        # All slot, stock, wallet and ledger changes commit together.
        slot_count, already = db.execute(select(
            func.count(Order.id),
            func.count(Order.id).filter(Order.customer_id == user.id)
        ).where(Order.slot_start == s, Order.state != OrderState.cancelled)).one()
        if slot_count >= SLOT_CAPACITY:
            raise HTTPException(409, "Slot is full")
        if already:
            raise HTTPException(409, "You already have an order in this slot")
    
        # 2. Lock item rows, check stock, decrement it
        total = 0
        order_lines = []  # remember (item, quantity) so we can build OrderLines in step 4
        # iterate in item_id order so two concurrent orders lock rows in the same order
        # (different order = possible deadlock)
        items = {item.id: item for item in db.scalars(select(MenuItem)
                 .where(MenuItem.id.in_([line.item_id for line in body.lines]))
                 .order_by(MenuItem.id).with_for_update()).all()}
        for l in sorted(body.lines, key=lambda x: x.item_id):
            item = items.get(l.item_id)
            # also reject items the kitchen withdrew (item.available is False)
            if not item or not item.available or item.stock < l.quantity:
                raise HTTPException(409, f"Item {l.item_id} unavailable")
            item.stock -= l.quantity                          # FR-10: reserve stock now
            total += item.price * l.quantity   # use integer fils, not float
            order_lines.append((item, l.quantity))
    
        # 3. Lock wallet row, check balance, write a ledger row
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id).with_for_update())
        if wallet.balance < total:
            raise HTTPException(402, "Insufficient balance")
        wallet.balance -= total
    
        # 4. Create Order + OrderLines with a 4-digit pickup code
        order = Order(
            customer_id=user.id,
            slot_start=s,
            state=OrderState.placed,
            total=total,
            pickup_code=f"{secrets.randbelow(10000):04d}",    # "0000".."9999", keeps leading zeros
        )
        db.add(order)
        db.flush()                                            # runs the INSERT so order.id exists
    
        for item, qty in order_lines:
            db.add(OrderLine(order_id=order.id, item_id=item.id,
                             quantity=qty, price=item.price))  # price snapshot at order time
        db.add(WalletTransaction(wallet_id=wallet.id, amount=-total, kind=TxKind.payment,
                                 reference=f"order:{order.id}"))                    # link ledger row to the order
        db.add(AuditEntry(actor_id=user.id, action="ORDER_PLACED", target=f"order:{order.id}"))  # FR-16
    
        # return something useful (the code is shown to the customer when the order is ready)
    return {"status": "placed", "order_id": order.id, "total": total}


# ======================================================================================
# FR-02 / FR-14: MENU
# ======================================================================================
class MenuItemIn(BaseModel):                       # body for creating an item (manager)
    name: str = Field(min_length=1)
    price: int = Field(ge=0)                       # fils (1 JD = 1000 fils)
    stock: int = Field(ge=0)
    tags: str = ""                                 # comma separated dietary/allergen tags

class MenuItemUpdate(BaseModel):                   # body for editing name/price/tags (all optional)
    name: Optional[str] = Field(default=None, min_length=1)
    price: Optional[int] = Field(default=None, ge=0)
    tags: Optional[str] = None
    available: Optional[bool] = None               # NEW: the manager can only re-enable (True), see update_menu_item

class StockIn(BaseModel):                          # body for setting today's stock
    stock: int = Field(ge=0)


def _menu_dict(i: MenuItem):
    # Tags are included so the UI can show dietary/allergen info (FR-14)
    return {"id": i.id, "name": i.name, "price": i.price, "stock": i.stock,
            "tags": i.tags, "available": i.available}


# Let PostgreSQL serialize its ordered rows once, avoiding per-row mapping on the API worker.
_PG_MENU = text("""
    SELECT (SELECT coalesce(json_agg(visible ORDER BY id), '[]')::text
            FROM (SELECT id, name, price, stock, tags, available FROM menuitem
                  WHERE u.role IN ('manager', 'admin', 'kitchen') OR (available AND stock > 0)) visible)
    FROM "user" u WHERE u.email = :email
      AND NOT EXISTS (SELECT 1 FROM revokedsession WHERE key = :session_key)
""")


@app.get("/menu")
def get_menu(request: Request):
    if engine.dialect.name == "postgresql":
        params = {"email": session_email(request), "session_key": revocation_key(request)}
        with engine.connect() as conn:
            payload = conn.scalar(_PG_MENU, params)
        if payload is None:
            raise HTTPException(401, "Unknown user")
        return Response(content=payload, media_type="application/json")
    # A left join distinguishes an authenticated empty menu from an unknown account.
    account = authenticated_user_query(request).with_only_columns(User.role).subquery()
    can_see_item = account.c.role.in_((Role.manager, Role.admin, Role.kitchen)) | (
        MenuItem.available.is_(True) & (MenuItem.stock > 0)
    )
    fields = (MenuItem.id, MenuItem.name, MenuItem.price, MenuItem.stock, MenuItem.tags, MenuItem.available)
    query = select(*fields).select_from(account).outerjoin(MenuItem, can_see_item).order_by(MenuItem.id)
    with engine.connect() as conn:
        rows = conn.execute(query).mappings().all()
    if not rows:
        raise HTTPException(401, "Unknown user")
    return JSONResponse([dict(row) for row in rows if row["id"] is not None])


@app.post("/menu", status_code=201)
def create_menu_item(body: MenuItemIn, user=Depends(require_role(Role.manager)), db: Session = Depends(get_db)):
    with business_transaction(db):
        item = MenuItem(name=body.name, price=body.price, stock=body.stock, tags=body.tags)
        db.add(item)
        db.flush()                                 # so item.id exists for the audit row
        _audit(db, user.id, "MENU_CREATED", f"menuitem:{item.id}")
    return _menu_dict(item)


@app.put("/menu/{item_id}")
def update_menu_item(item_id: int, body: MenuItemUpdate,
                     user=Depends(require_role(Role.manager)), db: Session = Depends(get_db)):
    with business_transaction(db):
        item = db.scalar(select(MenuItem).where(MenuItem.id == item_id).with_for_update())
        if not item:
            raise HTTPException(404, "Item not found")
        # Only overwrite the fields the manager actually sent
        if body.name is not None:
            item.name = body.name
        if body.price is not None:
            item.price = body.price                # old orders keep their own price snapshot (OrderLine.price)
        if body.tags is not None:
            item.tags = body.tags
        # NEW: re-enable a withdrawn item. Hiding an item must go through the kitchen withdraw,
        # because that is where the refunds of affected orders happen (FR-12).
        if body.available is not None:
            if not body.available:
                raise HTTPException(422, "Use the kitchen withdraw to withdraw an item")
            item.available = True
        _audit(db, user.id, "MENU_UPDATED", f"menuitem:{item.id}")
    return _menu_dict(item)


@app.put("/menu/{item_id}/stock")
def set_menu_stock(item_id: int, body: StockIn,
                   user=Depends(require_role(Role.manager)), db: Session = Depends(get_db)):
    with business_transaction(db):
        item = db.scalar(select(MenuItem).where(MenuItem.id == item_id).with_for_update())
        if not item:
            raise HTTPException(404, "Item not found")
        item.stock = body.stock                    # today's stock; the DB CHECK keeps it >= 0
        _audit(db, user.id, "STOCK_SET", f"menuitem:{item.id}")
    return _menu_dict(item)


# ======================================================================================
# FR-03: SLOTS (remaining capacity)
# ======================================================================================

@app.get("/slots")
def list_slots(day: Optional[date] = None, user=Depends(current_user), db: Session = Depends(get_db)):
    day = day or datetime.now().date()
    if day.weekday() not in WORKING_DAYS:
        return []
    start = datetime(day.year, day.month, day.day, 8, 0)     # first slot 08:00
    end = datetime(day.year, day.month, day.day, 15, 0)      # last slot starts 14:45, ends 15:00

    # One query: orders per slot_start, cancelled orders do not occupy a slot
    rows = db.execute(
        select(Order.slot_start, func.count(Order.id))
        .where(Order.slot_start >= start, Order.slot_start < end, Order.state != OrderState.cancelled)
        .group_by(Order.slot_start)).all()
    taken_by_slot = {r[0]: r[1] for r in rows}

    earliest = datetime.now() + timedelta(minutes=20)        # same 20-minute rule as place_order
    slots = []
    t = start
    while t < end:
        taken = taken_by_slot.get(t, 0)
        remaining = max(0, SLOT_CAPACITY - taken)
        slots.append({"slot_start": t.isoformat(), "taken": taken, "remaining": remaining,
                      "capacity": SLOT_CAPACITY, "bookable": remaining > 0 and t >= earliest})
        t += timedelta(minutes=15)
    return slots


# ======================================================================================
# FR-05: CANCEL
# ======================================================================================
def _refund_order(db: Session, order: Order, now: datetime):
    """Refund the full total, restore stock, mark the order cancelled.
    Must run INSIDE a `with db.begin()` block. Also reused for FR-12 (item withdrawal)
    and for the stuck-order rule of the uncollected job."""
    # Common business lock already held; refund ledger and stock commit together.
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == order.customer_id).with_for_update())
    db.add(WalletTransaction(wallet_id=wallet.id, amount=order.total,
                             kind=TxKind.refund, reference=f"order:{order.id}"))
    wallet.balance += order.total

    # Restore stock (FR-10), items locked in id order like place_order to avoid deadlocks
    lines = db.scalars(select(OrderLine).where(OrderLine.order_id == order.id)).all()
    for ln in sorted(lines, key=lambda x: x.item_id):
        item = db.scalar(select(MenuItem).where(MenuItem.id == ln.item_id).with_for_update())
        item.stock += ln.quantity

    order.state = OrderState.cancelled
    order.closed_at = now


@app.post("/orders/{order_id}/cancel")
def cancel_order(order_id: int, user=Depends(require_role(Role.customer)), db: Session = Depends(get_db)):
    with business_transaction(db):
        now = datetime.now()
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404, "Order not found")
        if order.customer_id != user.id:                      # customers cancel only their own orders
            raise HTTPException(403, "Not your order")
        if order.state != OrderState.placed:                  # kitchen already started it, or it is closed
            raise HTTPException(409, "Order can no longer be cancelled")
        if now > order.slot_start - timedelta(minutes=15):    # cancellation window closed
            raise HTTPException(409, "Too late: cancellation closes 15 minutes before the slot")
        _refund_order(db, order, now)
        _audit(db, user.id, "ORDER_CANCELLED", f"order:{order.id}")
    return {"status": "cancelled", "order_id": order.id, "refunded": order.total}


# small helper endpoint so the customer UI can show their orders and the pickup code (FR-06).
# The code is only revealed when the order is ready.
@app.get("/orders/mine")
def my_orders(user=Depends(require_role(Role.customer)), db: Session = Depends(get_db)):
    orders = db.scalars(select(Order).where(Order.customer_id == user.id)
                        .order_by(Order.slot_start.desc())).all()
    return [{"order_id": o.id, "slot_start": o.slot_start.isoformat(), "state": o.state.value,
             "total": o.total,
             "pickup_code": o.pickup_code if o.state == OrderState.ready and datetime.now() < o.slot_start + timedelta(minutes=PICKUP_GRACE_MINUTES) else None}
            for o in orders]


# ======================================================================================
# FR-06: KITCHEN
# ======================================================================================
@app.get("/kitchen/queue")
def kitchen_queue(all_dates: bool = False, user=Depends(require_role(Role.kitchen)),
                  db: Session = Depends(get_db)):
    query = select(Order).where(Order.state.in_([OrderState.placed, OrderState.preparing, OrderState.ready]))
    if not all_dates:
        day_start = datetime.combine(datetime.now().date(), datetime.min.time())
        query = query.where(Order.slot_start >= day_start, Order.slot_start < day_start + timedelta(days=1))
    orders = db.scalars(query.order_by(Order.slot_start, Order.id)).all()
    queue = []
    for o in orders:
        items = db.execute(                                   # item names + quantities of this order
            select(MenuItem.name, OrderLine.quantity)
            .join(MenuItem, MenuItem.id == OrderLine.item_id)
            .where(OrderLine.order_id == o.id)).all()
        # pickup_code is NOT sent to the kitchen; the customer shows it at the counter
        queue.append({"order_id": o.id, "slot_start": o.slot_start.isoformat(), "state": o.state.value,
                      "items": [{"name": n, "quantity": q} for n, q in items]})
    return queue


@app.get("/notifications/ready")
def ready_notifications(user=Depends(require_role(Role.customer)), db: Session = Depends(get_db)):
    """Durable in-app ready notices derived from committed order state."""
    cutoff = datetime.now() - timedelta(minutes=PICKUP_GRACE_MINUTES)
    orders = db.scalars(select(Order).where(
        Order.customer_id == user.id, Order.state == OrderState.ready,
        Order.slot_start > cutoff).order_by(Order.slot_start, Order.id)).all()
    return [{"order_id": o.id, "pickup_code": o.pickup_code,
             "slot_start": o.slot_start.isoformat(),
             "ready_at": o.ready_at.isoformat() if o.ready_at else None}
            for o in orders]


def _kitchen_transition(db: Session, order_id: int, user: User,
                        from_state: OrderState, to_state: OrderState, action: str):
    """Valid transitions only: placed -> preparing -> ready."""
    with business_transaction(db):
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404, "Order not found")
        if order.state != from_state:
            raise HTTPException(409, f"Order is {order.state.value}, expected {from_state.value}")
        if datetime.now() >= order.slot_start + timedelta(minutes=PICKUP_GRACE_MINUTES):
            raise HTTPException(409, "Order pickup window has expired")
        order.state = to_state
        if to_state == OrderState.ready:
            order.ready_at = datetime.now()                   # the uncollected job counts from the slot, not from here
        _audit(db, user.id, action, f"order:{order.id}")
    return {"status": to_state.value, "order_id": order_id}


@app.post("/orders/{order_id}/preparing")
def mark_preparing(order_id: int, user=Depends(require_role(Role.kitchen)), db: Session = Depends(get_db)):
    return _kitchen_transition(db, order_id, user, OrderState.placed, OrderState.preparing, "ORDER_PREPARING")


@app.post("/orders/{order_id}/ready")
def mark_ready(order_id: int, user=Depends(require_role(Role.kitchen)), db: Session = Depends(get_db)):
    return _kitchen_transition(db, order_id, user, OrderState.preparing, OrderState.ready, "ORDER_READY")


# ======================================================================================
# FR-07: PICKUP AT THE COUNTER
# ======================================================================================
class PickupIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{4}$")          # exactly 4 digits (FR-07)

@app.post("/orders/{order_id}/pickup")
def pickup_order(order_id: int, body: PickupIn,
                 user=Depends(require_role(Role.cashier)), db: Session = Depends(get_db)):
    wrong = False
    with business_transaction(db):
        now = datetime.now()
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404, "Order not found")
        if order.state != OrderState.ready:
            raise HTTPException(409, f"Order is {order.state.value}, not ready")
        if now >= order.slot_start + timedelta(minutes=PICKUP_GRACE_MINUTES):
            raise HTTPException(409, "Pickup window expired")
        target = f"order:{order.id}"
        failures = db.scalar(select(func.count(AuditEntry.id)).where(
            AuditEntry.target == target, AuditEntry.action == "PICKUP_CODE_FAILED",
            AuditEntry.timestamp > now - timedelta(minutes=PICKUP_RETRY_MINUTES)))
        if failures >= PICKUP_MAX_FAILURES:
            raise HTTPException(429, "Too many incorrect codes; retry after five minutes")
        if not secrets.compare_digest(order.pickup_code, body.code):
            wrong = True
            db.add(AuditEntry(actor_id=user.id, action="PICKUP_CODE_FAILED", target=target, timestamp=now))
        else:
            order.state = OrderState.collected
            order.closed_at = now
            _audit(db, user.id, "ORDER_COLLECTED", target)
    # Commit failed attempts before returning the error.
    if wrong:
        raise HTTPException(403, "Wrong pickup code")
    return {"status": "collected", "order_id": order.id}


# ======================================================================================
# FR-13: WALLET TOP-UP
# ======================================================================================
class TopupIn(BaseModel):
    customer_email: str
    amount: int = Field(gt=0)                      # fils, must be positive

@app.post("/wallet/topup", status_code=201)
def topup_wallet(body: TopupIn, user=Depends(require_role(Role.cashier)), db: Session = Depends(get_db)):
    with business_transaction(db):                               # ledger row + balance change commit together
        target = db.scalar(select(User).where(User.email == body.customer_email.strip().lower()))
        if not target or target.role != Role.customer:
            raise HTTPException(404, "Customer not found")
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == target.id).with_for_update())
        if not wallet:
            raise HTTPException(404, "Customer has no wallet")
        db.add(WalletTransaction(wallet_id=wallet.id, amount=body.amount, kind=TxKind.topup,
                                 reference=f"cashier:{user.id}"))   # same reference format as the seed data
        wallet.balance += body.amount
        _audit(db, user.id, "WALLET_TOPUP", f"wallet:{wallet.id}")
    return {"status": "topped_up", "balance": wallet.balance}


# ======================================================================================
# FR-08 / FR-09: UNCOLLECTED ORDERS JOB
# ======================================================================================
def mark_uncollected_orders() -> int:
    """Two rules, both based on slot_start <= now - 35 min (15 min slot + 20 min grace):
    1. A READY order becomes 'uncollected': no refund, one Strike (FR-08). 3 strikes in the last
       30 days block the customer for 7 days (FR-09). This is the return value.
    2. NEW: a PLACED or PREPARING order was never finished by the kitchen, so it is not the customer's
       fault: it is cancelled and fully refunded with NO strike (audit action ORDER_EXPIRED_REFUND).
    Uses its own Session because it runs in a scheduler thread, not inside a request.
    Safe to run twice at once: rows are locked and the state is re-checked by the query."""
    count = 0
    with Session(engine) as db:
        with business_transaction(db):
            now = datetime.now()
            cutoff = now - timedelta(minutes=PICKUP_GRACE_MINUTES)
            overdue = db.scalars(
                select(Order).where(Order.state == OrderState.ready, Order.slot_start <= cutoff)
                .with_for_update()).all()
            for order in overdue:
                order.state = OrderState.uncollected
                order.closed_at = now
                db.add(Strike(user_id=order.customer_id, order_id=order.id, time=now))
                # CHANGED: actor None = system (AuditEntry.actor_id is nullable now), not the customer
                _audit(db, None, "ORDER_UNCOLLECTED", f"order:{order.id}")

                db.flush()                                    # make the new Strike visible to the count below
                strikes = db.scalar(select(func.count(Strike.id)).where(
                    Strike.user_id == order.customer_id,
                    Strike.time >= now - timedelta(days=30)))
                if strikes >= 3:
                    customer = db.get(User, order.customer_id)
                    # do not extend a block that is already running
                    if not customer.blocked_until or customer.blocked_until <= now:
                        customer.blocked_until = now + timedelta(days=7)
                count += 1

            # NEW RULE: placed/preparing orders whose slot started more than 35 min ago were never
            # finished by the kitchen. Cancel, refund in full, NO strike.
            # Reuses _refund_order (wallet ledger row + stock restore + state=cancelled).
            stuck = db.scalars(
                select(Order).where(Order.state.in_([OrderState.placed, OrderState.preparing]),
                                    Order.slot_start <= cutoff)
                .order_by(Order.id).with_for_update()).all()   # id order = same lock order everywhere
            for order in stuck:
                _refund_order(db, order, now)
                _audit(db, None, "ORDER_EXPIRED_REFUND", f"order:{order.id}")
    return count


# Scheduler: every minute, hours 07:00-15:59 (covers the 07:00-16:00 window).
# NOTE: with several uvicorn workers every worker would start this job; it is still correct
# (rows are locked) but wasteful. Use one worker for the pilot.
scheduler = BackgroundScheduler()

@app.on_event("startup")
def start_scheduler():
    scheduler.add_job(mark_uncollected_orders, "cron", minute="*", hour="7-15",
                      id="uncollected_job", replace_existing=True)
    scheduler.start()

@app.on_event("shutdown")
def stop_scheduler():
    scheduler.shutdown(wait=False)


# lets you trigger the job by hand to demo / test objective 3 ("simulated week")
# without waiting for the clock. Admin only.
@app.post("/admin/run-uncollected-job")
def run_uncollected_job(user=Depends(require_role(Role.admin))):
    return {"marked_uncollected": mark_uncollected_orders()}


# ======================================================================================
# (FR-12): ITEM WITHDRAWAL
# The kitchen withdraws an item during the day. The item becomes unavailable and every order
# that contains it and is still in state "placed" is cancelled and fully refunded.
# Orders already "preparing" / "ready" are left alone (FR-12: "not yet being prepared").
# Reuses _refund_order (which also restores stock and writes the ledger row), so the wallet
# rule "balance == sum of ledger" keeps holding.
# ======================================================================================
@app.post("/menu/{item_id}/withdraw")
def withdraw_menu_item(item_id: int, user=Depends(require_role(Role.kitchen)), db: Session = Depends(get_db)):
    refunded = []                                             # order ids cancelled by this withdrawal
    with business_transaction(db):
        now = datetime.now()                                          # item flag + all refunds commit together
        item = db.scalar(select(MenuItem).where(MenuItem.id == item_id).with_for_update())
        if not item:
            raise HTTPException(404, "Item not found")
        item.available = False                                # place_order rejects unavailable items

        # Orders still in "placed" that contain this item. A subquery is used instead of
        # JOIN + DISTINCT because PostgreSQL does not allow FOR UPDATE together with DISTINCT.
        affected = db.scalars(
            select(Order).where(
                Order.state == OrderState.placed,
                Order.id.in_(select(OrderLine.order_id).where(OrderLine.item_id == item_id)))
            .order_by(Order.id).with_for_update()).all()      # id order = same lock order every time

        for order in affected:
            _refund_order(db, order, now)                     # refund + restore stock + state=cancelled
            _audit(db, user.id, "ORDER_WITHDRAWN_REFUND", f"order:{order.id}")
            refunded.append(order.id)
        _audit(db, user.id, "ITEM_WITHDRAWN", f"menuitem:{item.id}")
    return {"status": "withdrawn", "item_id": item_id, "cancelled_orders": refunded}


# ======================================================================================
# (FR-11): DAILY REPORT (manager)
# Definitions used (write them in the SRS so the figures are reproducible):
#   - an order belongs to the day of its slot_start
#   - revenue    = sum of totals of collected + uncollected orders (money the cafeteria keeps;
#                  cancelled orders were refunded, placed/preparing/ready are not final yet)
#   - top_items  = 3 items with the highest quantity in non-cancelled orders of the day
# ======================================================================================
@app.get("/reports/daily")
def daily_report(day: Optional[date] = None, latest: bool = False,
                 user=Depends(require_role(Role.manager)), db: Session = Depends(get_db)):
    if day is None and latest:
        latest_slot = db.scalar(select(Order.slot_start).order_by(Order.id.desc()).limit(1))
        if latest_slot is not None:
            day = latest_slot.date()
    day = day or datetime.now().date()
    start = datetime(day.year, day.month, day.day)
    end = start + timedelta(days=1)

    # Orders and money per state in one query
    rows = db.execute(
        select(Order.state, func.count(Order.id), func.coalesce(func.sum(Order.total), 0))
        .where(Order.slot_start >= start, Order.slot_start < end)
        .group_by(Order.state)).all()
    by_state = {state.value: {"orders": n, "total": int(money)} for state, n, money in rows}

    def count(name):                                          # helper: 0 when the state has no rows
        return by_state.get(name, {}).get("orders", 0)

    revenue = sum(by_state.get(n, {}).get("total", 0) for n in ("collected", "uncollected"))

    # Top 3 items by quantity; name is the tie-breaker so the result is deterministic
    top = db.execute(
        select(MenuItem.name, func.sum(OrderLine.quantity).label("qty"))
        .join(OrderLine, OrderLine.item_id == MenuItem.id)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.slot_start >= start, Order.slot_start < end, Order.state != OrderState.cancelled)
        .group_by(MenuItem.id, MenuItem.name)
        .order_by(func.sum(OrderLine.quantity).desc(), MenuItem.name)
        .limit(3)).all()

    return {"day": day.isoformat(),
            "orders": sum(v["orders"] for v in by_state.values()),
            "collected": count("collected"),
            "uncollected": count("uncollected"),
            "cancelled": count("cancelled"),
            "revenue": revenue,                               # fils
            "by_state": by_state,
            "top_items": [{"name": n, "quantity": int(q)} for n, q in top]}


# ======================================================================================
# (FR-16): AUDIT LOG VIEW (admin)
# Newest first. Optional filter ?action=ORDER_PLACED and ?limit=N (1-500).
# ======================================================================================
@app.get("/audit")
def audit_log(limit: int = Query(100, ge=1, le=500), action: Optional[str] = None,
              user=Depends(require_role(Role.admin)), db: Session = Depends(get_db)):
    q = select(AuditEntry)
    if action:
        q = q.where(AuditEntry.action == action)
    rows = db.scalars(q.order_by(AuditEntry.id.desc()).limit(limit)).all()
    return [{"id": r.id, "actor_id": r.actor_id, "action": r.action, "target": r.target,   # actor_id None = system
             "timestamp": r.timestamp.isoformat()} for r in rows]

# NFR-02: readiness check exposes no personal data or internal diagnostics.
@app.get("/healthz", include_in_schema=False)
def healthz():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        return Response(status_code=503, headers={"Cache-Control": "no-store"})
    return {"status": "ok"}

class SecurityHeadersMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
                    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
                )
                headers["Cache-Control"] = "no-store"
                if scope["scheme"] == "https":
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        await self.app(scope, receive, send_headers)


app.add_middleware(SecurityHeadersMiddleware)

from Backend.accounts import make_accounts_router
app.include_router(make_accounts_router(get_db, current_user))

# Same-origin frontend and API; register static files AFTER all API routes.
install_auth(app, get_db, lambda: engine)
app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "Frontend", html=True), name="frontend")
