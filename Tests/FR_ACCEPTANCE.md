# CafeQuick functional acceptance guide (CSP_27)

Use the feature branch, a disposable database and separate browser profiles for each role. Never expose the local Keycloak realm publicly. Read [Identity setup](../Identity/README.md) for test accounts and credentials.

## 1. Start locally (Linux/macOS/Git Bash)

```bash
git fetch origin
git switch feature/fr-01-oidc
git pull --ff-only
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose -f Identity/compose.yaml up -d
# Wait for the Keycloak discovery URL to respond.
# WARNING: the seed command resets the database; use a disposable local DB only.
python Database/cafequick_db.py
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CAFEQUICK_LOCAL_HTTP=1
export PUBLIC_BASE_URL=http://localhost:8000
export OIDC_ISSUER=http://localhost:8080/realms/cafequick
python -m uvicorn Backend.main:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000/. The backend serves the frontend; do not start a separate frontend server. Default work days are Sunday–Thursday; choose a future working-day slot at least 20 minutes ahead. Keep the host timezone consistent with Jordan local time. For same-day kitchen tests use an actual working day during service hours.

## 2. Automated tests

In another terminal in the repository root, activate the same environment:

```bash
python -m pytest Tests -q --cov=Backend --cov-report=term-missing
python -m pytest Tests/test_accounts.py -v
python -m pytest Tests/test_backend.py -v
python -m pytest Tests/test_backend.py -k "fr03 or fr06 or fr07 or fr13 or concurrent" -v
```

The suite freezes business time and creates disposable SQLite databases by default. For PostgreSQL, install `psycopg[binary]` and set `CAFEQUICK_TEST_POSTGRES_URL` to a disposable PostgreSQL database using a `postgresql+psycopg://` URL. The database role needs schema creation rights. Each test creates and removes a uniquely named schema. OIDC tests mock the provider exchange; passing them does not establish live Keycloak interoperability. Expect no failed tests and at least 70% backend statement coverage. Record the actual output, date and commit in the report.

## 3. Manual functional acceptance

| ID | Action | Expected |
|---|---|---|
| FR-01 | Sign in through Keycloak as each of customer, kitchen, cashier, manager, admin. Create a verified new customer in the test realm and log in twice. Sign out. | Correct role screen; one zero-balance wallet; repeat login preserves account; unauthenticated API rejected. |
| FR-02 | Manager creates/edits a menu item and sets stock to zero, then positive. | Price and stock updated; zero-stock item hidden from customer. |
| FR-03 | Customer orders five total units in a valid slot, tries six, a closed day, a non-grid time, a slot less than 20 minutes ahead and a second order for same slot. | Valid order accepted; invalid requests rejected. Automated test proves 20 orders accepted and overflow rejected. |
| FR-04 | Compare wallet balance and history before/after ordering; try an unaffordable order. | Exact integer-fils payment; insufficient funds rejected; no stock or ledger changes on failed order. |
| FR-05 | Cancel a placed order at least 15 minutes before pickup; attempt after preparing or past cancellation window. | Full refund, restored stock, freed slot; invalid cancellation refused. |
| FR-06 | Kitchen changes order placed → preparing → ready; keep customer page visible in another profile. | Within one polling cycle (15 s plus request time), ready banner and code appear on customer page, including after reload; kitchen cannot see code. |
| FR-07 | Cashier enters incorrect code, then correct code; repeat pickup. Use automated tests for expiry and repeated guessing. | Wrong code rejected, correct code collects once, five failures throttle further attempts, expired pickup refused. |
| FR-08 | Run frozen-clock automated expiry test. | At slot start + 35 minutes (end + 20), ready becomes uncollected; no refund; exactly one strike. |
| FR-09 | Run strike tests for three within 30 days, two strikes and old strikes. | Seven-day block on third; fewer/old strikes do not block; blocked ordering rejected. |
| FR-10 | Compare manager stock before order, after order and after cancellation; run last-stock concurrency test. | Quantity reserved and returned exactly; no overselling. |
| FR-11 | Manager opens daily report on the slot date after collecting and expiring orders. | Order counts, collected/uncollected, retained revenue and top three items correct. |
| FR-12 | Kitchen withdraws item present in one placed and one preparing order. | Item unavailable; placed order refunded/cancelled; preparing order unchanged. |
| FR-13 | Cashier tops up a customer wallet; try funding a staff account or self-funding as customer. | Customer balance and ledger rise exactly; staff funding and customer self-funding refused. |
| FR-14 | Manager adds dietary/allergen tags to an available item; customer views menu. | Tags visible. |
| FR-15 | Not applicable to MVP. | Loyalty points deferred according to scope. |
| FR-16 | Admin checks audit after ordering, cancellation, top-up, kitchen changes, pickup and scheduled job. | Appropriate actor/action records; system actor for automatic job; non-admin access rejected. |

Use the tests, rather than changing the real machine clock, for time boundaries and simulated strikes. Capture screenshots for live OIDC and UI flows and actual terminal results for automated tests. See [acceptance evidence](ACCEPTANCE_EVIDENCE.md) for measured results and open release checks.

## 4. Open decisions and limitations

- Interpret 1–5 items as total units and use Sunday–Thursday as the configurable campus work week; confirm with sponsor.
- Ready notification is an in-app notice (no email/browser push when closed); confirm channel with sponsor.
- Existing stuck placed/preparing timeout refund rule requires sponsor approval.
- Coarse business-write serialization reduces deadlock risk but needs PostgreSQL and peak-load testing.
- The live FR-01 result uses the simulated university realm. Campus provider integration and public deployment remain separate acceptance checks.
