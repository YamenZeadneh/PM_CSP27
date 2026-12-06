> **Quick start:** Use the [live course demo](#live-course-demo) for the presentation. [Run locally](#1-تشغيل-المشروع) to work on the code, and use the [Identity guide](Identity/README.md) for local Keycloak setup.

# PM_CSP27
CafeQuick: Cafeteria Pre-Order & Pickup System (SE440 capstone, JUST)

## Live course demo

Open [CafeQuick](https://cafequick-csp27.onrender.com/) and sign in with
`student1@uni.edu`, `kitchen@uni.edu`, `cashier@uni.edu`, `manager@uni.edu`, or
`admin@uni.edu`. The demo password for all five accounts is
`CafeQuick-Demo-Only-2026!`. Customer wallets open with 50 JD. Use **Switch account**
to return to the sign-in form.

Select **Create account** to register a new customer. New demo customers also
start with a 50 JD wallet.

Render serves the app from GitHub `main`. To publish a code update, push it to
`main`, then select **Manual Deploy → Deploy latest commit** in Render.

## Code Status

The remaining pilot acceptance checks are listed below.

| NFR | Open check |
|---|---|
| 01 | Meet the p95 target below 1 second at 500 concurrent users. The recorded CI run measured 2.122 s for menu requests and 5.079 s for order requests. |
| 02 | Measure 99.5% pilot availability. |
| 03 | Verify pilot identity-provider configuration and session revocation. |
| 04 | Complete the authenticated OWASP assessment. |
| 05 | Obtain university approval for privacy, retention, and backup policies. |
| 06 | Complete the manual WCAG 2.1 AA review. |
| 07 | Verify Safari and complete the cross-browser acceptance checks. |
| 09 | Verify hourly backups in the pilot and off-host backup protection. |

**TA decisions to confirm** include the five-unit order cap, Sunday–Thursday service days, in-app pickup notifications, refunds for expired placed or preparing orders, and pickup-code retry limits.

[Acceptance evidence](Tests/ACCEPTANCE_EVIDENCE.md) · [NFR acceptance guide](Operations/NFR_ACCEPTANCE.md) · [CI load benchmark](https://github.com/YamenZeadneh/PM_CSP27/actions/runs/47657487316)

---

Contents: [Code Status](#code-status) | 1 Run locally | 2 Project in 5 lines | 3 Architecture and file map | 4 Business rules and where they live | 5 Walkthrough of place_order | 6 Concepts you must be able to explain | 7 Order life cycle | 8 Accounts and roles | 9 REST API | 10 Tests | 11 Front end | 12 Gaps vs the brief (be honest in the exam) | 13 Likely exam questions | 14 Presentation outline | 15 Sources to study | 16 Diagrams (PMP 5 and 6; legacy) | 17 CafeQuick — Architecture Diagrams and ADRs

---

## 1. تشغيل المشروع

### 1.1 النسخة المنشورة

افتح [نسخة العرض](https://cafequick-csp27.onrender.com/) واستخدم [حسابات الديمو](#live-course-demo). يتم تشغيل الواجهة والـAPI من نفس الرابط.

### 1.2 التشغيل المحلي على Windows

تحتاج Python وDocker مع Docker Compose لتشغيل Keycloak محلياً. من مجلد المشروع، شغّل الأوامر التالية في PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose -f Identity/compose.yaml up -d

$env:DATABASE_URL = 'sqlite:///cafequick_test.db'
if (-not (Test-Path .\cafequick_test.db)) {
    .\.venv\Scripts\python.exe Database/cafequick_db.py
}
$env:SESSION_SECRET = (.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))")
$env:CAFEQUICK_LOCAL_HTTP = '1'
$env:PUBLIC_BASE_URL = 'http://localhost:8000'
$env:OIDC_ISSUER = 'http://localhost:8080/realms/cafequick'

.\.venv\Scripts\python.exe -m uvicorn Backend.main:app --host 127.0.0.1 --port 8000
```

افتح [http://localhost:8000/](http://localhost:8000/) بعد بدء Keycloak. يقدّم FastAPI الواجهة والـAPI معاً. إعادة تشغيل أمر إضافة البيانات التجريبية على قاعدة موجودة تعيد إنشاء جداولها. لتشغيل المشروع على Linux أو macOS، راجع [دليل Identity](Identity/README.md).

### 1.3 مسار العرض

هذه الخطوات للنسخة المنشورة.

1. سجّل الدخول بحساب الزبون `student1@uni.edu` أو أنشئ حساب زبون جديداً في النسخة المنشورة. اختر صنفاً وموعد استلام متاحاً وأرسل الطلب.
2. اضغط **Switch account** وسجّل الدخول بحساب المطبخ `kitchen@uni.edu`. اختر **Start preparing** ثم **Mark ready** للطلب.
3. ارجع إلى حساب الزبون وافتح **My orders** للحصول على رقم الطلب ورمز الاستلام المكوّن من أربعة أرقام.
4. سجّل الدخول بحساب الكاشير `cashier@uni.edu`، وأدخل رقم الطلب والرمز في **Hand over order**.
5. سجّل الدخول بحساب المدير `manager@uni.edu`، وافتح التقرير حسب تاريخ الاستلام. يظهر الطلب تحت **Collected** ويدخل مبلغه في الإيرادات.

---

## 2. Project in 5 lines

- Web app: customers pre-order food for a 15-minute pickup slot and pay from a campus wallet.
- Kitchen sees a queue by slot; cashier hands over against a 4-digit code and tops up wallets; manager sees a daily report; admin sees the audit log.
- Rules that cost money or fairness (slot capacity, stock, wallet, refunds, strikes) are enforced in the back end inside one database transaction, never only in the browser.
- Stack: FastAPI (Python) + SQLModel/SQLAlchemy + SQLite (dev/tests) or PostgreSQL (pilot) + plain HTML/CSS/JavaScript + APScheduler + pytest.
- The hosted demo uses email and password with a signed session. Local Keycloak provides a separate OIDC test setup.

---

## 3. Architecture and file map

Three tiers: browser front end -> REST API (modular monolith, one deployable) -> relational DB. One extra component: a scheduled job inside the API process.

| File | Responsibility |
|---|---|
| `Database/cafequick_db.py` | Tables (SQLModel), CHECK constraints, partial unique index, engine (`DATABASE_URL` env var, default SQLite), seed data |
| `Backend/main.py` | FastAPI and same-origin static files, business endpoints, role checks and the uncollected-order scheduler |
| `Backend/auth.py` | Demo and local account sign-in, registration, OIDC and signed sessions |
| `Backend/accounts.py` | `/me` account details and customer-only `/wallet/history` |
| `Frontend/common.js` | `api()` request helper, sign-in, tabs per role, one delegated click listener, 15 s auto-refresh |
| `Frontend/customer.js` | Slots, menu, cart, my orders and wallet |
| `Frontend/staff.js` | Kitchen queue, withdraw, cashier, report, stock editor, audit, job button |
| `Tests/conftest.py` | Temp DB per test, frozen clock (`CLOCK`, `FakeDatetime`), helpers (`make_user`, `make_item`, `add_order`, `balance_and_ledger`) |
| `Tests/test_backend.py`, `Tests/test_accounts.py` | Requirement-named tests |

Data model (money is integer fils, 1 JD = 1000 fils):
User 1-0..1 Wallet; Wallet 1-* WalletTransaction (ledger); User 1-* Order; Order 1-* OrderLine (price snapshot); Order 0..1 Strike; MenuItem 1-* OrderLine; AuditEntry (actor nullable = system).

---

## 4. Business rules and where they live

| Rule | Brief | Enforced in | Proven by |
|---|---|---|---|
| 1–5 total units across distinct menu items | FR-03 | `OrderIn`/`LineIn` plus database quantity checks | `test_more_than_5_lines_rejected` and the order validation tests |
| Slot on 15-min grid, 08:00 to 14:45 start | FR-03 | `place_order` | `test_invalid_slot_is_422` |
| At least 20 min ahead | FR-03 | `place_order` | `test_slot_less_than_20_minutes_ahead_is_422` |
| Max 20 orders per slot | FR-03 | `place_order` count + PG advisory lock | `test_slot_capacity_is_20_objective2` |
| One order per customer per slot | FR-03 | `place_order` check + partial unique index `one_order_per_slot` | `test_one_order_per_customer_per_slot`, `test_reorder_same_slot_after_cancel` |
| Pay from wallet, never below 0 | FR-04 | `place_order` + CHECK `wallet_non_negative` | `test_wallet_never_below_zero_...` |
| Stock reserved at order, released at cancel | FR-10 | `place_order`, `_refund_order` + CHECK `stock_non_negative` | `test_stock_is_never_oversold_objective2`, cancel tests |
| Cancel until 15 min before slot, only if `placed` | FR-05 | `cancel_order` | `test_cancel_before_window_...`, `test_cancel_after_window_is_409` |
| Kitchen placed -> preparing -> ready, customer notified | FR-06 | `_kitchen_transition` and `ready_notifications` | `test_kitchen_flow_and_pickup_code` |
| Pickup needs correct 4-digit code, cashier only | FR-07 | `pickup_order` (`compare_digest`) | same test |
| Ready order, slot_start + 35 min passed -> uncollected, no refund, strike | FR-08 | `mark_uncollected_orders` | `test_uncollected_orders_get_strike_...` |
| 3 strikes in 30 days -> blocked 7 days | FR-09 | `mark_uncollected_orders`, checked in `place_order` | same, `test_two_strikes_do_not_block`, `test_old_strikes_...` |
| Daily report | FR-11 | `daily_report` | `test_daily_report_numbers` |
| Withdraw item, refund `placed` orders only | FR-12 | `withdraw_menu_item` | `test_withdrawal_refunds_only_...` |
| Cashier top-up | FR-13 | `topup_wallet` | `test_topup_...` |
| Tags shown | FR-14 | `_menu_dict`, customer.js | `test_customer_sees_only_...` |
| Audit log | FR-16 | `_audit` inside each transaction, `/audit` | `test_audit_log_...` |
| Roles | FR-01 | `require_role` (401 then 403) | `test_role_is_enforced_403` |

The 35 minutes = 15-minute slot length + 20-minute grace. Know this number.

---

## 5. Walkthrough of place_order (the core of the project)

1. `require_role(customer)`: 401 without a valid session, 403 for a signed-in account without the customer role.
2. Cheap checks outside the transaction: working day, grid and service hours. Lead time and block status are checked inside the transaction.
3. `business_transaction(db, slot=s)` starts the transaction. An exception rolls back related writes.
4. PostgreSQL takes a shared business-write lock and an exclusive advisory lock for the pickup slot. SQLite serializes writes within one process.
5. Count non-cancelled orders in slot (>= 20 -> 409). Count customer's orders in slot (-> 409).
6. For each line, in `item_id` order: `SELECT ... FOR UPDATE` the item, check available and stock, decrement, add price x qty to total. Sorted order prevents deadlocks.
7. Lock wallet row, check balance (-> 402), subtract, add ledger row (kind payment, negative).
8. Insert Order (random 4-digit code with `secrets`), flush to get the id, insert OrderLines with price snapshot, set ledger reference `order:<id>`, add audit row.
9. Commit. Return id and total.

Why `current_user` calls `db.commit()`: its SELECT auto-starts a transaction on the shared session, and `with db.begin()` fails if one is open.

---

## 6. Concepts you must be able to explain

- **Transaction (ACID)**: money, stock and slot checks are one unit. Partial failure leaves nothing changed (test: wallet 500, cheap item + expensive item -> 402, stock of cheap item unchanged).
- **Row locks `FOR UPDATE`** and **lock ordering**: prevent lost updates and deadlocks. SQLite ignores them (one writer at a time), so the concurrency test is a smoke test only.
- **Advisory lock**: needed because "count orders in slot" has no row to lock.
- **Defense in depth**: Pydantic validation -> API checks -> DB CHECK constraints. Even buggy code cannot make a negative wallet or negative stock.
- **Ledger**: balance is a cached sum of `WalletTransaction` rows; `balance_and_ledger()` in tests asserts they match. `ledger_sign` CHECK stops wrong-sign rows.
- **Integer fils**: no floating point error with money.
- **Price snapshot** in `OrderLine.price`: later price edits do not change old orders.
- **Partial unique index** (`WHERE state != 'cancelled'`): one active order per customer per slot, but re-ordering after cancel works (this was a bug that returned 500).
- **Pickup code hidden until ready** and **never sent to kitchen**: kitchen cannot hand over by itself; only cashier verifies.
- **`secrets.compare_digest`**: constant-time compare.
- **Audit with `actor_id = None`** for system actions (scheduled job).
- **Scheduler**: APScheduler cron every minute, hours 7 to 15. One uvicorn worker only, otherwise each worker runs the job (still correct because of locks, but wasteful).
- **Idempotent job**: second run finds nothing (state already changed).
- **Frozen clock in tests**: business rules depend on time; `FakeDatetime` is patched into `main`. Note `accounts.py` uses the real clock (see `test_me_returns_strikes_30d`).
- **Event delegation** (front end): one `document` click listener handles every `data-action` button, including buttons created later by `innerHTML`.
- **`esc()`**: escapes text before `innerHTML` (XSS, OWASP A03).

---

## 7. Order life cycle

| From | To | Trigger | Function |
|---|---|---|---|
| (new) | placed | customer POST /orders | `place_order` |
| placed | cancelled | customer cancel (>= 15 min before slot) or kitchen withdraws an item | `cancel_order`, `withdraw_menu_item` |
| placed | preparing | kitchen | `_kitchen_transition` |
| preparing | ready | kitchen, sets `ready_at`, notifies | `_kitchen_transition` |
| ready | collected | cashier with correct code | `pickup_order` |
| ready | uncollected | job, slot_start < now - 35 min; strike, no refund | `mark_uncollected_orders` |
| placed or preparing | cancelled | job, same cutoff, kitchen never finished; full refund, NO strike, audit `ORDER_EXPIRED_REFUND` | `mark_uncollected_orders` (extra rule, not in the brief) |

---

## 8. Accounts and roles

Use the [demo credentials](#live-course-demo) on the hosted site. CafeQuick opens the customer or staff page based on the account role and enforces role permissions on the server.

| Role | What to show |
|---|---|
| Customer | Place and cancel orders, view pickup codes and wallet history |
| Kitchen | View open orders by pickup date and time, prepare orders, mark them ready and withdraw items |
| Cashier | Confirm handover with the order ID and pickup code, or top up a customer wallet |
| Manager | View daily order counts, revenue and Top items, or manage menu and stock |
| Admin | View the audit log and run the uncollected-order job |

**Create account** creates a customer. Hosted demo customers receive a fixed 50 JD opening credit once. Staff do not receive wallets. The separate local Keycloak setup provides [OIDC test identities](Identity/README.md).

---

## 9. REST API

Business endpoints require the signed session cookie. Send `X-CafeQuick-Request: 1` for authenticated writes and demo credential submissions. The route table below is the API reference.

| Method and path | Role | Requirement | What it does |
|---|---|---|---|
| `POST /auth/demo/login` | public in hosted demo | FR-01 | Sign in with an email and password. |
| `POST /auth/local/register` | public in hosted demo and loopback development | FR-01 | Create a customer account and start a session. |
| `POST /auth/logout` | signed in | FR-01 | Clear the session. |
| `GET /me` | any | FR-01 | Name, role, wallet balance, block status, strikes in 30 days. |
| `GET /wallet/history` | customer | FR-04 | Balance and the last 30 ledger rows. |
| `GET /menu` | any | FR-02, FR-14 | Customers see available items in stock. Kitchen, manager and admin see all. |
| `POST /menu` | manager | FR-02 | Create an item. |
| `PUT /menu/{id}` | manager | FR-02 | Edit name, price, tags; can re-enable but not hide an item. |
| `PUT /menu/{id}/stock` | manager | FR-02 | Set today's stock. |
| `POST /menu/{id}/withdraw` | kitchen | FR-12 | Withdraw an item, refund orders not yet being prepared. |
| `GET /slots?day=YYYY-MM-DD` | signed in | FR-03 | Pickup times, capacity and booking availability for the chosen working day. |
| `POST /orders` | customer | FR-03, FR-04, FR-10 | Place an order: slot, stock and wallet checks in one transaction. |
| `GET /orders/mine` | customer | FR-05, FR-06 | Own orders; the pickup code appears only when the order is ready. |
| `POST /orders/{id}/cancel` | customer | FR-05 | Cancel until 15 minutes before the slot; refund and restore stock. |
| `GET /kitchen/queue?all_dates=true` | kitchen | FR-06 | Open orders sorted by pickup date and time. Without the flag, returns today's queue. |
| `POST /orders/{id}/preparing` | kitchen | FR-06 | placed to preparing. |
| `POST /orders/{id}/ready` | kitchen | FR-06 | Mark an order ready. The customer sees an in-app notice and pickup code. |
| `POST /orders/{id}/pickup` | cashier | FR-07 | Hand over against the 4-digit code. |
| `POST /wallet/topup` | cashier | FR-13 | Add money to a customer wallet. |
| `GET /reports/daily` | manager | FR-11 | Order counts by status, revenue and top three items for a pickup date. Accepts `day` or `latest=true`. |
| `GET /audit` | admin | FR-16 | Audit log, newest first, optional `action` filter. |
| `POST /admin/run-uncollected-job` | admin | FR-08, FR-09 | Run the uncollected-orders job now. |

The report groups orders by their pickup date. Revenue includes collected and uncollected orders. Top items are ranked by quantity across non-cancelled orders, with item name as the tie-breaker. The manager page defaults to the latest order's pickup date and refreshes every 15 seconds while open.

---

## 10. Tests

Run: `pytest Tests --cov=Backend --cov-report=term-missing`. Each test gets a fresh SQLite file; the clock starts Monday 2026-11-09 07:00 and tests move `CLOCK["now"]`.

Groups: auth/roles, menu, ordering rules, cancellation, kitchen + pickup, top-up, uncollected job, withdrawal, manager CRUD, report, audit, concurrency smoke test, DB-constraint tests, accounts. Each test name carries the requirement or objective it proves (use this for the traceability matrix).

Objective 2 ("never overfill, oversell, or go below zero") is proven by: slot capacity test, stock test, wallet test, concurrency test, plus the DB CHECK constraints.
Objective 3 ("simulated week") is proven by the job tests and the admin "run job" endpoint.

---

## 11. Front end

- Two static pages, no framework. `data-page` on `<body>` tells `common.js` which account type the page accepts.
- The shared API helper uses the same-origin session cookie, sends the write-request header and shows status messages. Diagnostics display the method, path and status code.
- `GET /me` after sign-in gives role and balance; tabs are built from the role (`TABS`). Backend still enforces roles (the UI is convenience, not security).
- Cart is built in the DOM (`#lines`); total is computed from `menuCache`; Place order is disabled when the cart is empty, the wallet is too low, or the user is blocked.
- Accessibility (NFR-06): skip link, focus outline, 44 px buttons, state shown as text not only colour, `aria-live` toast, `prefers-reduced-motion`.
- The signed HTTP-only session cookie restores the signed-in account on reload.

---

## 12. Known limitations and gaps vs the brief

- The [hosted course demo](#live-course-demo) uses test credentials, synthetic wallet balances and a separate PostgreSQL schema. A university pilot needs approved identity and data policies.
- Customers receive in-app ready notifications. Email and browser push are outside the current demo.
- Keep one Uvicorn worker while APScheduler runs inside the app process. A multi-worker deployment needs coordinated scheduling.
- Loyalty points (FR-15, Could) are outside the MVP.
- See [Code Status](#code-status) for outstanding pilot checks and [acceptance evidence](Tests/ACCEPTANCE_EVIDENCE.md) for recorded results. The Gantt dates are planning estimates.

---

## 13. Likely exam questions (short answers)

1. How do you guarantee a slot never exceeds 20 orders? One transaction, count inside it, PostgreSQL advisory lock per slot, test with 21 users.
2. How is a negative wallet prevented? Balance check under row lock + CHECK `balance >= 0`.
3. Why a ledger? Auditability; finance can reconcile; balance == sum of rows.
4. Why integers for money? Exactness (constraint in 29.3.5).
5. A customer cancels 14 minutes before the slot. Result? 409, window closed.
6. Kitchen withdraws an item that is in a `preparing` order. Result? Order untouched; only `placed` orders are refunded.
7. When does a ready order become uncollected? When `slot_start + 15 + 20` minutes have passed (job runs every minute).
8. What happens at the third strike within 30 days? `blocked_until = now + 7 days`; `place_order` returns 403. A running block is not extended.
9. Why does the kitchen not see the pickup code? Prevents handing over without the customer; cashier verifies.
10. Why is the clock frozen in tests? Rules depend on time.
11. What would you change for production? Integrate the approved university identity provider and complete the pilot security, availability and backup checks.
12. Why a modular monolith? Small team, one deployable, easy to test (ADR in PMP 5).
13. Change request scenario (Section C): trace FR -> design element -> code -> test using sections 4 and 10, then show the change-control steps from PMP 4/14.
14. Calculations (Section B: business case, earned value, risk reserve) use your own PMP figures; they are not in this repo. Re-derive them from your PMP 0, 7, 10 before the test.

---

## 14. Presentation outline (every member must speak; 6 marks)

1. Problem and goal, objectives (sponsor view).
2. Process: life cycle, schedule, cost, risk (PMP 2, 6, 7, 10).
3. Architecture: diagrams 1 to 3, ADRs.
4. Data model and the order state machine (diagrams 4, 5).
5. Core rules demo logic: place_order walkthrough (section 5).
6. Live demo: sign up, place an order, prepare it, mark it ready, collect it as cashier, and verify the manager report and audit log. Explain timeout and strike rules using test evidence.
7. Test evidence and coverage; security and gaps (section 12).
8. Lessons learned and closure.

---

## 15. Sources to study

Official:
- FastAPI tutorial (dependencies, security, testing): https://fastapi.tiangolo.com/tutorial/
- SQLModel: https://sqlmodel.tiangolo.com/
- SQLAlchemy 2.0 (sessions, transactions, `with_for_update`): https://docs.sqlalchemy.org/en/20/
- PostgreSQL explicit locking and advisory locks: https://www.postgresql.org/docs/current/explicit-locking.html
- SQLite partial indexes: https://www.sqlite.org/partialindex.html
- APScheduler user guide: https://apscheduler.readthedocs.io/
- pytest fixtures and monkeypatch: https://docs.pytest.org/
- OWASP Top 10: https://owasp.org/www-project-top-ten/
- OpenID Connect Core: https://openid.net/specs/openid-connect-core-1_0.html
- WCAG 2.1 quick reference: https://www.w3.org/WAI/WCAG21/quickref/
- C4 model: https://c4model.com/
- Mermaid syntax: https://mermaid.js.org/

Book (the official treatment of transactions, isolation, locks): Kleppmann, Designing Data-Intensive Applications, chapter 7.
Course side: PMBOK Guide (PMI) and SWEBOK V4 (IEEE Computer Society) for the PMP sections.

---

# 16. CafeQuick diagrams (PMP section 5 and 6)

These historical diagrams preserve earlier design work and wireframes. Use [Section 17](#17-cafequick--architecture-diagrams-and-adrs) for the current architecture and [the live demo](#live-course-demo) for the current interface.

## 1. C4 level 1: system context

```mermaid
flowchart LR
    cust["Customer<br/>student or staff"]
    kit["Kitchen staff"]
    cash["Cashier"]
    mgr["Manager and Admin"]
    cq["CafeQuick<br/>pre-order and pickup system"]
    idp["Identity provider<br/>OpenID Connect test provider"]
    mail["E-mail service"]
    push["Browser push service"]
    cust -->|"orders, cancels, sees pickup code"| cq
    kit -->|"sees queue, marks preparing and ready"| cq
    cash -->|"hands over by code, tops up wallets"| cq
    mgr -->|"menu, stock, reports, audit log"| cq
    cq -->|"authenticates users"| idp
    cq -->|"ready notices"| mail
    cq -->|"ready notices"| push
```

## 2. C4 level 2: containers

```mermaid
flowchart LR
    user["Browser<br/>customers and staff"]
    subgraph cafequick["CafeQuick"]
        fe["Front end<br/>HTML and JavaScript, two pages<br/>index.html customers, staff.html staff<br/>static files over HTTPS"]
        api["Back-end API<br/>Python FastAPI modular monolith<br/>main.py rules + accounts.py sign-up and /me<br/>owns slot, stock, wallet, cancel, pickup rules"]
        job["Uncollected-order job<br/>APScheduler inside the API process<br/>runs every minute 07:00-15:59"]
        db[("Relational database<br/>PostgreSQL for the pilot<br/>SQLite for dev and tests")]
    end
    idp["Identity provider<br/>Keycloak"]
    mail["E-mail service"]
    push["Browser push service"]
    user -->|HTTPS| fe
    fe -->|"REST JSON over HTTPS"| api
    api --> db
    job --> db
    api -->|OpenID Connect| idp
    api --> mail
    api --> push
```

## 3. Deployment view

```mermaid
flowchart TB
    subgraph client["Client devices"]
        b["Browsers: Chrome, Firefox, Safari, Edge<br/>phones from 360 px wide"]
    end
    subgraph host["Cloud free tier or university virtual machine"]
        proxy["Reverse proxy with TLS<br/>HTTPS only"]
        subgraph app["Application host"]
            static["Static front-end files"]
            uv["uvicorn, ONE worker<br/>FastAPI app + APScheduler job"]
        end
        pg[("PostgreSQL")]
        bk["Hourly backup job<br/>pg_dump 07:00-16:00<br/>restore tested before go-live"]
        kc["Keycloak test identity provider"]
    end
    ext["E-mail service and push service"]
    b -->|HTTPS 443| proxy
    proxy --> static
    proxy --> uv
    uv --> pg
    uv --> kc
    uv --> ext
    bk --> pg
    ci["Git repository and CI pipeline<br/>one pipeline run deploys (NFR-10)"] -.->|deploy| host
```

## 4. Entity-relationship diagram (matches Database/cafequick_db.py)

```mermaid
erDiagram
    USER ||--o| WALLET : has
    USER ||--o{ ORDER : places
    USER ||--o{ STRIKE : receives
    USER ||--o{ AUDITENTRY : performs
    WALLET ||--o{ WALLETTRANSACTION : "ledger rows"
    ORDER ||--|{ ORDERLINE : contains
    ORDER ||--o| STRIKE : "may cause"
    MENUITEM ||--o{ ORDERLINE : "appears in"
    USER {
        int id PK
        string name
        string email UK
        string role
        datetime blocked_until
    }
    WALLET {
        int id PK
        int user_id FK
        int balance "fils, CHECK >= 0"
    }
    WALLETTRANSACTION {
        int id PK
        int wallet_id FK
        int amount "fils, signed"
        string kind "topup, payment, refund"
        string reference
        datetime time
    }
    MENUITEM {
        int id PK
        string name
        int price "fils"
        int stock "CHECK >= 0"
        string tags
        bool available
    }
    ORDER {
        int id PK
        int customer_id FK
        datetime slot_start "UNIQUE with customer_id"
        string state
        int total "fils"
        string pickup_code
        datetime ready_at
        datetime closed_at
    }
    ORDERLINE {
        int id PK
        int order_id FK
        int item_id FK
        int quantity "CHECK 1 to 5"
        int price "unit price snapshot"
    }
    STRIKE {
        int id PK
        int user_id FK
        int order_id FK "UNIQUE"
        datetime time
    }
    AUDITENTRY {
        int id PK
        int actor_id FK
        string action
        string target
        datetime timestamp
    }
```

## 5. Order state machine

```mermaid
stateDiagram-v2
    [*] --> placed : customer places order (paid, stock reserved)
    placed --> cancelled : customer cancels until 15 min before slot, or kitchen withdraws an item
    placed --> preparing : kitchen starts
    preparing --> ready : kitchen marks ready, customer notified
    ready --> collected : counter checks 4-digit code
    ready --> uncollected : slot ended 20 min ago, no refund, strike
    cancelled --> [*]
    collected --> [*]
    uncollected --> [*]
```

## 6. Sequence: place an order (slot, stock, wallet checks)

```mermaid
sequenceDiagram
    actor C as Customer
    participant FE as Front end
    participant API as Back-end API
    participant DB as Database
    C->>FE: choose items and slot
    FE->>API: POST /orders (X-User-Email, slot_start, lines)
    API->>API: role is customer, slot on 15-min grid, 08:00-15:00, at least 20 min ahead, not blocked
    API->>DB: BEGIN
    API->>DB: count orders in slot (not cancelled)
    alt slot already has 20 orders
        API-->>FE: 409 Slot is full
    else customer already has an order in slot
        API-->>FE: 409 One order per slot
    else slot ok
        API->>DB: lock item rows in id order, check available and stock, decrement
        alt item unavailable or stock too low
            API->>DB: ROLLBACK
            API-->>FE: 409 Item unavailable
        else stock ok
            API->>DB: lock wallet row, check balance
            alt balance below total
                API->>DB: ROLLBACK
                API-->>FE: 402 Insufficient balance
            else balance ok
                API->>DB: debit wallet, insert payment ledger row, insert order, order lines, audit row
                API->>DB: COMMIT
                API-->>FE: 201 order id and total
            end
        end
    end
    FE-->>C: confirmation or error message
```

## 7. Sequence: counter pickup

```mermaid
sequenceDiagram
    actor C as Customer
    actor K as Kitchen
    actor S as Cashier
    participant API as Back-end API
    participant DB as Database
    participant N as E-mail and push
    K->>API: POST /orders/id/preparing
    API->>DB: placed to preparing, audit row
    K->>API: POST /orders/id/ready
    API->>DB: preparing to ready, ready_at, audit row
    API->>N: notify customer
    C->>API: GET /orders/mine
    API-->>C: pickup code (only when state is ready)
    C->>S: shows 4-digit code
    S->>API: POST /orders/id/pickup (code)
    API->>DB: lock order, state must be ready
    alt code does not match
        API-->>S: 403 Wrong pickup code
    else code matches
        API->>DB: ready to collected, closed_at, audit row
        API-->>S: 200 collected
    end
```

## 8. Sequence: uncollected-order job

```mermaid
sequenceDiagram
    participant T as Scheduler (every minute, 07:00-15:59)
    participant J as mark_uncollected_orders
    participant DB as Database
    T->>J: run
    J->>DB: BEGIN, lock ready orders with slot_start before now minus 35 min
    loop each overdue order
        J->>DB: state uncollected, closed_at, no refund
        J->>DB: insert Strike, audit row
        J->>DB: count strikes of this customer in last 30 days
        opt count is 3 or more and no block running
            J->>DB: set blocked_until to now plus 7 days
        end
    end
    J->>DB: COMMIT
    J-->>T: number of orders marked
```

## 9. Schedule: Gantt (PMP section 6)

```mermaid
gantt
    title CafeQuick schedule baseline (week 1 = 2026-10-05, placeholder date)
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Critical path
    A Team, charter, working agreement (wk1-2)   :crit, a, 2026-10-05, 2026-10-19
    B Requirements and backlog (wk3-4)           :crit, b, 2026-10-19, 2026-11-02
    C Architecture and design baseline (wk5-6)   :crit, c, 2026-11-02, 2026-11-16
    E Environment, CI, Keycloak (wk7)            :crit, e, 2026-11-16, 2026-11-23
    Sprint 1 sign-in, menu, slots, ordering      :crit, s1, 2026-11-23, 2026-12-07
    Sprint 2 cancel, kitchen, pickup, top-up     :crit, s2, 2026-12-07, 2026-12-21
    Sprint 3 withdrawal, strikes, report, deploy :crit, s3, 2026-12-21, 2027-01-04
    F Final report and MVP freeze (wk14)         :crit, f, 2027-01-04, 2027-01-11
    section Parallel work
    D PMP sections 0-16 drafting (wk3-7)         :d, 2026-10-19, 2026-11-23
    Wireframes (wk5-6)                           :w, 2026-11-02, 2026-11-16
    Threat model and test plan (wk6-7)           :t, 2026-11-09, 2026-11-23
    PMP 17-20 and closure drafts (wk13-14)       :z, 2026-12-28, 2027-01-11
    section Milestones
    Week-7 checkpoint PMP 0-16                   :milestone, m7, 2026-11-23, 0d
    Presentation and online test (wk15)          :milestone, m15, 2027-01-18, 0d
```

## 10. Schedule: network and critical path (PMP section 6)

```mermaid
flowchart LR
    A["A Team and charter<br/>wk1-2"] --> B["B Requirements<br/>wk3-4"] --> C["C Architecture and design<br/>wk5-6"] --> E["E Environment, CI, Keycloak<br/>wk7"] --> S1["Sprint 1<br/>wk8-9"] --> S2["Sprint 2<br/>wk10-11"] --> S3["Sprint 3<br/>wk12-13"] --> F["F Final report, MVP freeze<br/>wk14"]
    B --> D["D PMP 0-16 drafting<br/>wk3-7"]
    D --> M7(["Week-7 checkpoint"])
    C --> W["Wireframes<br/>wk5-6"] --> S1
    C --> T["Threat model and test plan<br/>wk6-7"] --> S1
    S3 --> Z["PMP 17-20 drafts<br/>wk13-14"] --> F
    F --> P(["Presentation and online test<br/>wk15"])
    classDef crit stroke:#c0392b,stroke-width:3px
    class A,B,C,E,S1,S2,S3,F crit
```

## 11. Low-fidelity wireframes (five main screens)

These are the planned layouts from the brief. The built pages also have a sign-in and create-account screen (wireframe 6) and a customer wallet screen.

Screen 1: Customer, menu and order

```
+------------------------------------------+
| CafeQuick           student1@uni.edu  [x]|
+------------------------------------------+
| Menu                                     |
| [ ] Falafel Sandwich  1.000 JD  vegan    |
|     qty [-] 1 [+]     stock 58           |
| [ ] Chicken Shawarma  2.500 JD  halal    |
|     qty [-] 0 [+]     stock 40           |
| Allergens: gluten, dairy (tap item)      |
+------------------------------------------+
| Pickup slot:  ( ) 12:00  3 left          |
|               (x) 12:15  9 left          |
|               ( ) 12:30  full            |
+------------------------------------------+
| Total 1.000 JD   Wallet 49.000 JD        |
|            [ Place order ]               |
+------------------------------------------+
```

Screen 2: Customer, my orders

```
+------------------------------------------+
| My orders                                |
+------------------------------------------+
| #14  12:15   PLACED      1.000 JD        |
|      [ Cancel ]  (until 12:00)           |
| #12  11:45   READY       2.500 JD        |
|      PICKUP CODE:  4 8 2 1               |
| #09  yesterday  UNCOLLECTED  strike 1/3  |
+------------------------------------------+
```

Screen 3: Kitchen queue

```
+------------------------------------------+
| Kitchen queue                  Withdraw  |
+------------------------------------------+
| 12:00 slot                               |
|  #11  2x Shawarma, 1x Coffee             |
|       [ Preparing ]                      |
|  #12  1x Falafel     PREPARING           |
|       [ Ready ]                          |
| 12:15 slot                               |
|  #14  1x Falafel     [ Preparing ]       |
+------------------------------------------+
```

Screen 4: Cashier

```
+------------------------------------------+
| Cashier                                  |
+------------------------------------------+
| Pickup:  order # [ 12 ]  code [ ____ ]   |
|                       [ Hand over ]      |
+------------------------------------------+
| Top-up:  customer e-mail [____________]  |
|          amount (fils)   [______]        |
|                       [ Add to wallet ]  |
+------------------------------------------+
```

Screen 5: Manager, daily report

```
+------------------------------------------+
| Daily report      day [ 2026-11-09 ]     |
+------------------------------------------+
| Orders 4   Collected 1   Uncollected 1   |
| Cancelled 1          Revenue 8.600 JD    |
+------------------------------------------+
| Top items:  1 Falafel 4                  |
|             2 Shawarma 2                 |
|             3 Coffee 1                   |
+------------------------------------------+
| Menu and stock [ edit ]                  |
+------------------------------------------+
```

Screen 6: Customer, create account (added with the account pages)

```
+------------------------------------------+
| [ I have an account ] [ Create account ] |
+------------------------------------------+
| Create an account                        |
| Full name        [____________________]  |
| University e-mail [___________________]  |
| Starting wallet balance (JD) [ 10 ]      |
|   [ 5 JD ] [ 10 JD ] [ 20 JD ] [ 50 JD ] |
| Demo setting. Maximum 100 JD.            |
|            [ Create account ]            |
+------------------------------------------+
| Chef or cashier? Staff sign-in           |
+------------------------------------------+
```

## 12. Sequence: create account and sign in (accounts.py)

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Front end
    participant API as Back-end API
    participant DB as Database
    U->>FE: choose Create an account, enter name, e-mail, starting balance
    FE->>API: POST /signup (name, email, initial_balance in fils)
    API->>API: e-mail not empty, balance 0 to 100000 fils, self-funding switch on
    API->>DB: BEGIN
    alt e-mail already has an account
        API->>DB: ROLLBACK
        API-->>FE: 409 This e-mail already has an account
    else new e-mail
        API->>DB: insert User with role customer, Wallet, opening top-up ledger row, audit row
        API->>DB: COMMIT
        API-->>FE: 201 created
        FE->>API: GET /me (X-User-Email)
        API->>DB: read user and wallet
        API-->>FE: name, role, balance
        FE-->>U: customer screens open, balance shown in the header
    end
```

## 13. Flow: which page and screens each role gets

```mermaid
flowchart LR
    ci["index.html<br/>customer page"] --> me["GET /me<br/>returns the role"]
    si["staff.html<br/>staff page"] --> me
    me -->|customer| cs["Order, My orders, Wallet"]
    me -->|kitchen| ks["Kitchen queue, withdraw an item"]
    me -->|cashier| cas["Hand over, wallet top-up"]
    me -->|manager| ms["Daily report, stock"]
    me -->|admin| ad["Audit log, run the job"]
    ci -.->|"staff account is refused"| me
    si -.->|"customer account is refused"| me
```


---

# 17. CafeQuick — Architecture Diagrams and ADRs

## 17.1 Runtime and deployment

- Render serves the hosted demo over HTTPS. FastAPI serves the static frontend and API, and stores demo accounts and orders in PostgreSQL.
- Local development defaults to SQLite. Keycloak supports local OIDC tests. A university pilot would require the approved campus identity provider.
- APScheduler runs in the API process. Ready notifications appear in the customer interface.

## 17.2 D1 — System context

```mermaid
flowchart LR
    customer["Customer"]
    kitchen["Kitchen staff"]
    cashier["Cashier"]
    manager["Manager"]
    admin["Administrator"]
    cq["CafeQuick web application"]
    customer -->|"browse, order, cancel, view ready code"| cq
    kitchen -->|"view queue, prepare, mark ready, withdraw"| cq
    cashier -->|"verify pickup, top up wallet"| cq
    manager -->|"manage menu/stock, view daily report"| cq
    admin -->|"view audit log, trigger job"| cq
    idp["Keycloak test identity provider"]
    cq -.->|"Local OIDC testing"| idp
    cq -->|"In-app ready notification"| customer
```

## 17.3 D2 — Container / logical architecture (implemented)

```mermaid
flowchart TB
    browser["User browser"]
    subgraph app["CafeQuick — single deployable application"]
        frontend["Static frontend<br/>HTML, CSS, JavaScript"]
        api["FastAPI REST API<br/>Backend/main.py"]
        accounts["Account router<br/>Backend/accounts.py"]
        scheduler["APScheduler job<br/>inside API process"]
    end
    db[("Relational database<br/>SQLite default for dev/tests<br/>PostgreSQL supported by DATABASE_URL")]
    browser -->|"HTTPS on Render; HTTP on loopback"| frontend
    frontend -->|"Same-origin JSON API + signed session cookie"| api
    api --- accounts
    api --> db
    scheduler -->|"updates overdue orders, strikes, audit"| db
    api -.->|"Local OIDC testing"| idp["Keycloak"]
```

## 17.4 D3 — Hosted course demo

```mermaid
flowchart TB
    browser["Browser"] -->|"HTTPS"| render["Render web service"]
    render --> app["FastAPI + static frontend + APScheduler"]
    app --> pg[("Render PostgreSQL, separate demo schema")]
    github["GitHub main"] -->|"Manual deploy"| render
```

See the [operational guide](Operations/NFR_ACCEPTANCE.md) for the separate pilot deployment design and verification.

## 17.5 D4 — Entity relationship diagram

```mermaid
erDiagram
    USER ||--o| WALLET : owns
    USER ||--o{ ORDER : places
    USER ||--o{ STRIKE : receives
    USER ||--o{ AUDITENTRY : performs
    WALLET ||--o{ WALLETTRANSACTION : records
    ORDER ||--|{ ORDERLINE : contains
    ORDER ||--o| STRIKE : may_cause
    MENUITEM ||--o{ ORDERLINE : referenced_by
    USER { int id PK string email UK string role datetime blocked_until }
    WALLET { int id PK int user_id FK int balance_fils }
    WALLETTRANSACTION { int id PK int wallet_id FK int amount_fils string kind string reference datetime time }
    MENUITEM { int id PK string name int price_fils int stock string tags boolean available }
    ORDER { int id PK int customer_id FK datetime slot_start string state int total_fils string pickup_code datetime ready_at datetime closed_at }
    ORDERLINE { int id PK int order_id FK int item_id FK int quantity int unit_price_snapshot_fils }
    STRIKE { int id PK int user_id FK int order_id FK datetime time }
    AUDITENTRY { int id PK int actor_id FK string action string target datetime timestamp }
```

## 17.6 D5 — Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> placed : customer order accepted
    placed --> preparing : kitchen starts
    preparing --> ready : kitchen marks ready
    ready --> collected : cashier verifies pickup code
    ready --> uncollected : cutoff reached; strike; no refund
    placed --> cancelled : customer cancellation / kitchen withdrawal
    preparing --> cancelled : system timeout refund rule (extra implementation)
    cancelled --> [*]
    collected --> [*]
    uncollected --> [*]
```

## 17.7 D6 — Place-order sequence and transaction boundary

```mermaid
sequenceDiagram
    actor C as Customer
    participant FE as Browser frontend
    participant API as FastAPI
    participant DB as SQL database
    C->>FE: select items and pickup slot
    FE->>API: POST /orders with signed session cookie
    API->>API: validate role, slot, lead time, block
    API->>DB: BEGIN
    opt PostgreSQL
      API->>DB: acquire transaction advisory lock for slot
    end
    API->>DB: count slot orders and customer's active order
    API->>DB: lock item rows in item_id order
    API->>DB: validate/decrement stock
    API->>DB: lock wallet, validate/debit balance
    API->>DB: insert order, lines, ledger row, audit row
    API->>DB: COMMIT
    API-->>FE: order id and total
    Note over DB: Any exception rolls back all related changes
```

## 17.8 D7 — Kitchen ready and cashier pickup

```mermaid
sequenceDiagram
    actor K as Kitchen
    actor C as Customer
    actor S as Cashier
    participant FE as Browser
    participant API as FastAPI
    participant DB as Database
    K->>FE: select preparing / ready action
    FE->>API: POST state transition
    API->>DB: update state + audit in transaction
    API-->>FE: success
    Note over API: The customer page polls for in-app ready notices
    C->>FE: refresh own orders
    FE->>API: GET /orders/mine
    API-->>FE: pickup code only when state=ready
    C->>S: present code
    S->>FE: enter order id and code
    FE->>API: POST /orders/{id}/pickup
    API->>DB: lock order, verify ready state and code
    API->>DB: mark collected + audit
    API-->>FE: collected
```

## 17.9 D8 — Scheduled uncollected-order processing

```mermaid
sequenceDiagram
    participant APS as APScheduler
    participant JOB as mark_uncollected_orders
    participant DB as Database
    APS->>JOB: invoke every minute in configured hours
    JOB->>DB: begin transaction / select overdue orders
    loop each eligible order
      JOB->>DB: lock order and re-check state/cutoff
      JOB->>DB: ready -> uncollected; insert strike and audit
      opt third strike in rolling 30 days
        JOB->>DB: set blocked_until (7 days) if no active block
      end
      opt placed/preparing timeout rule
        JOB->>DB: refund, restore stock, cancel and audit
      end
    end
    JOB->>DB: commit
    Note over APS,DB: Run one application worker in current deployment model
```

## 17.10 Architecture Decision Records (ADRs)

### ADR-001 — Modular monolith
**Status:** Accepted. Keep one FastAPI deployable with separate modules/routers. This fits a small capstone team and preserves shared transaction boundaries. Trade-off: modules share one deployment and must maintain clear interfaces.

### ADR-002 — Relational persistence with SQLModel / SQLAlchemy
**Status:** Accepted. Use relational tables and constraints; SQLite for local development/tests and PostgreSQL for pilot. The domain requires transactions, foreign keys and constraints. SQLite does not prove PostgreSQL row-lock behavior; PostgreSQL integration tests are required.

### ADR-003 — Atomic order placement and database-enforced invariants
**Status:** Accepted. Reserve stock, debit wallet, create order/lines, ledger and audit records in one transaction. PostgreSQL uses a transaction advisory lock per slot and row locks for stock/wallet. Validate the concurrency strategy against PostgreSQL before pilot.

### ADR-004 — Static browser frontend with REST/JSON API
**Status:** Accepted. Use static HTML/CSS/JavaScript pages calling FastAPI. The backend remains authoritative for authorization and business rules. Client-side checks are usability only, never security controls.

### ADR-005 — Signed sessions with demo accounts and OIDC testing
**Status:** Accepted for the course demo. Use email and password on Render and Keycloak for local OIDC tests. Campus-provider integration remains a pilot requirement.

### ADR-006 — APScheduler in the API process
**Status:** Accepted for prototype; deployment constraint. Run the job inside the API process and use one Uvicorn worker. For multi-worker deployment, move scheduling to a dedicated worker or add distributed coordination.

### ADR-007 — Integer fils and wallet transaction ledger
**Status:** Accepted. Store money as integer fils and record top-up/payment/refund ledger rows. Reconcile cached wallet balance to ledger totals and test concurrent spending.

### ADR-008 — In-app ready notifications
**Status:** Implemented. The customer page polls for ready orders and displays the pickup code in-app.

## 17.11 Architecture sign-off checklist

- [ ] Team reviews diagrams against current code and agrees the target architecture.
- [ ] TA/sponsor confirms the additional placed/preparing timeout-refund behavior.
- [ ] Verify the approved campus OIDC provider before a real-user pilot.
- [ ] Confirm in-app ready notifications with the TA.
- [ ] Meet the documented peak-load latency target in PostgreSQL.
- [ ] Record pilot availability and off-host backup evidence.
- [ ] Record ADR authors, dates and team-approved amendments.
