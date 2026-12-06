# NFR implementation, acceptance and operating guide

Course basis: CSP_27 Brief, pp. 16–17. This document distinguishes implementation, controlled-test evidence and acceptance in an operating pilot.

## Verification matrix (2026-12-06)

| NFR | Evidence and remaining acceptance |
|---|---|
| 01 | PostgreSQL shared admission gate, per-slot advisory locks, sorted item row locks and combined query. [500-user benchmark](https://github.com/YamenZeadneh/PM_CSP27/actions/runs/47657487316) accepted all 500 menu and all 500 order requests; menu p95 1.345 s (193/500 under 1 s), order p95 3.661 s (21/500 under 1 s). **FAIL**; profile and repeat on pilot hardware, with a realistic sustained 11:30–12:30 workload. Prior benchmark: 1.184 s menu, 4.368 s order on different hardware. Do not claim direct speedup without identical conditions. |
| 02 | Readiness checks DB; external HTTPS probe and missing-sample-aware report implemented. **Not measured** over a real pilot interval; run monitor on an independent host. |
| 03 | Live local Keycloak all-role flow passed Dec 5; TLS and HSTS on controlled local reverse proxy passed Dec 6. Deployed public HTTPS with approved identity provider, exact redirect and session policy still pending. |
| 04 | [CI dependency audit and Bandit](https://github.com/YamenZeadneh/PM_CSP27/actions/runs/47657584424) passed with no known dependency vulnerabilities and no Bandit findings at configured severity. Not a full OWASP release sign-off; see assessment below. |
| 05 | Minimal data, privacy notice, no diagnostic payload display, no-store responses, protected append-only finance fields/rows in deployed PostgreSQL. University policy approval, authorized retention/archive and backup handling remain required. |
| 06 | Responsive/focus/tab-key improvements; automated axe audit in CI. Manual keyboard, screen reader, zoom, contrast and WCAG 2.1 AA audit remain required. |
| 07 | Prior actual Edge acceptance passed. New CI checks Chrome, Edge, Firefox and WebKit engine at 360/1280 px; actual Safari and real-phone acceptance still pending. |
| 08 | [CI 47657343386](https://github.com/YamenZeadneh/PM_CSP27/actions/runs/47657343386): 62 tests passed on each DB; SQLite 93.95%, PostgreSQL 95.16% backend statement coverage. **PASS** for that revision. |
| 09 | Prior full-sized restore drill and Dec 6 controlled Compose backup/restore passed. Hourly scheduler included; real pilot run, off-host encrypted backup and monitoring evidence pending. |
| 10 | Dec 6 CI passed one-command Compose build/start, verified TLS via locally trusted CA, readiness, backup/restore and cleanup. **PASS for controlled deployment**; actual hosted environment not yet provisioned. |

## Deploy (NFR-03, 09, 10)

Prepare Docker/Compose, an approved HTTPS OIDC provider with a registered exact callback URL, DNS, and unique secrets. Do **not** use the public test-realm credentials. The default bind is loopback, intentionally not publicly exposed. For a public DNS deployment only after security sign-off, configure HTTP_BIND=0.0.0.0 and restrict the host firewall to required web ports.

Copy Operations/env.example to .env; use a strong random URL-safe database password (avoid URI metacharacters) and SESSION_SECRET (at least 32 characters). Do not commit .env. Deploy:

```bash
docker compose up -d --build --wait
```

The schema initialization does not delete existing data. A fresh DB has no menu/role accounts: authorized operators must provision staff roles and seed only synthetic demo data, not run the destructive seed against an existing pilot. This deployment uses an external OIDC provider, not the local development realm. Public HTTPS uses Caddy's automatic certificates for a correctly configured public hostname; localhost uses a local CA, trusted only by explicitly enrolled test clients. PostgreSQL and API are not published as host ports.

Check with curl https://your-host/healthz and docker compose ps. Verify login with all five roles. Inspect logs for errors, not user data. For upgrades take a backup, preserve the volumes, use a reviewed commit/tag, run tests and rollback to the known prior image/tag if necessary; schema migrations must be reviewed separately. Do not use docker compose down -v on persistent data.

## Availability

On a separate machine or monitoring service:

```bash
python Operations/monitor.py --output availability.csv probe https://your-host
python Operations/monitor.py --output availability.csv report 2026-12-07T07:00 2026-12-07T16:00
```

Report complete elapsed intervals in Asia/Amman. A missing or failed sample counts as unavailable. Verify OIDC separately: readiness does not guarantee login or full end-to-end operation. Keep monitor and availability evidence independent of the service under test. Sponsor must approve the measurement period, working days and treatment of planned maintenance.

## Backup and recovery

The backup container makes an atomic, readable custom-format PostgreSQL dump once per hour 08:00–15:59 on configured working days. It retries failures and keeps rolling local copies (14 days by default; this is **backup rotation, not finance-record retention**). Check docker compose logs backup; inspect dump names. Rehearse a restore into a new disposable database:

```bash
docker compose exec -T backup sh /backup.sh --once
docker compose exec -T backup sh -c 'ls -lt /backups/*.dump'
docker compose exec -T backup sh /restore-check.sh /backups/cafequick-YYYYMMDD-HHMMSS.dump
```

Restore script verifies ledger totals, stock/wallet nonnegativity and prints counts, then deletes only the disposable restore database. At pilot start, compare counts and balances to a consistent source snapshot, record elapsed recovery time, and maintain encrypted off-host copies with restricted access. A local Docker volume alone does not protect from loss of the host.

## Finance privacy (NFR-05)

The PostgreSQL deployment guard prevents DELETE/TRUNCATE and changes to amount, wallet identity, type and time. Transaction reference may be filled during the original atomic order creation. Never delete records younger than five years; no automatic purge is configured. Retaining older ledger rows indefinitely is not final policy: sponsor/finance must approve an archive/opening-balance approach that preserves reconciliation and the university data-protection policy. Restrict database and backup operator access, use encrypted off-host copies, do not share logs or real data in GitHub, document lawful access and correction procedures. The app stores only required domain data and minimal security/audit metadata, not passwords or payment-card details. Real-user pilot remains blocked until policy approval.

## OWASP release checklist (NFR-04)

| Area | Existing control / pending test |
|---|---|
| Access control | Role regression and owner checks; manually test every route for cross-account data access. |
| Cryptographic failures | OIDC, signed HttpOnly sessions, TLS and no-store; validate certificate chain, secret rotation, backup encryption and production session revocation. |
| Injection | Parameterized ORM queries, escaped frontend rendering and CSP; run authenticated input/XSS tests. |
| Insecure design | Transaction constraints, pickup throttling, strike logic; review threat model and abuse scenarios. |
| Security misconfiguration | Private app/database ports, CSP, HSTS, disabled API schema docs; validate production proxy, identity and container configuration. |
| Vulnerable components / supply chain | pip-audit and Bandit CI; pin reviewed dependencies and container image digests before release; review CI permissions. |
| Authentication failures | Verified OIDC, anti-forgery and session expiry tests; real provider and account lifecycle/revocation review. |
| Integrity failures | Atomic ledger, backup restore; dependency/artifact review and least-privilege database role design pending. |
| Logging / alerting | Audit and health monitor; incident alerts, failed-login visibility and response drill pending. |
| Server-side request handling | Fixed configured OIDC issuer, no user-controlled outbound URLs; verify issuer configuration and no unnecessary egress. |

A clean tool scan is not evidence that all high/critical vulnerabilities are absent. Complete a threat-model review and an authenticated dynamic assessment in the isolated pilot before release, record findings and retest remediations. Do not scan third-party infrastructure without authorization.

## Browser/accessibility verification

CI runs axe WCAG 2.0/2.1 A/AA-tagged checks and reflow at 360/1280 px using Chrome, Edge, Firefox and WebKit engine. Run actual Safari on an Apple device; WebKit is not Safari. Check keyboard-only navigation, logical focus/skip link, 200% zoom and 320px reflow, visible focus, contrast, error announcements, headings/labels, dynamic ready notices, screen-reader operation, and order completion under one minute with five participants. Save browser versions and screenshots/results. Automated axe passes cannot establish full WCAG compliance.

## Repeat tests

```bash
python -m pytest Tests --cov=Backend --cov-fail-under=70
# Set CAFEQUICK_TEST_POSTGRES_URL to an isolated disposable PostgreSQL URL first
python -m pytest Tests --cov=Backend --cov-fail-under=70
python Tests/load_benchmark.py
```

The load benchmark creates and drops an isolated schema with 3,000 customers, 40 menu items and 1,500 historical orders spread over three working days (a single cafeteria has at most 560 slots/orders per service day at the specified capacity). Two 500-request ASGI bursts are measured separately; sustained hosted traffic and actual lunch-hour evidence are distinct. The benchmark deliberately returns a failing exit code if the target is missed.

AI declaration: ChatGPT drafted performance changes, headers, privacy controls, monitoring, deployment, backup/restore, automated verification and this guide. Team must review, approve architecture/privacy decisions, verify actual pilot evidence and record amendments in the appendix.
