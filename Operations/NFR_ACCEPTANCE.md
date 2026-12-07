# NFR implementation, acceptance and operating guide

Course basis: CSP_27 Brief, pp. 16–17. This document distinguishes implementation, controlled-test evidence and acceptance in an operating pilot.

## Desktop verification on 7 December 2026

The team can reproduce the following checks using the Desktop copy, disposable databases and synthetic accounts. All times use Asia/Amman. The public course demo received one read-only readiness request.

### Render observation period and HTTPS identity verification

The pilot availability target applies to the Render course demo. The Windows task `CafeQuick-Render-Pilot-20261207` samples its public HTTPS readiness endpoint from this PC once per service minute, Sunday through Thursday, 07:00–16:00 Amman time, from 7 December 2026 through 6 January 2027. The current Windows user must be signed in and the PC awake and online. A missing observation counts as unavailable. Two outside-hours diagnostics recorded a timeout after 8.219 s and then a successful response in 359 ms. Both are excluded from the service-hour calculation.

Samples are appended to `Operations/pilot-evidence/render-availability-20261207.csv`. The task `CafeQuick-Render-Report-20270107` is scheduled for 00:05 on 7 January, with catch-up enabled when the user is available. It writes the measured result to `Operations/pilot-evidence/render-availability-summary.txt`. The target is 99.5%.

The course brief specifies a simulated OIDC provider. A fresh Desktop test used Keycloak and CafeQuick over loopback HTTPS with an exact HTTPS callback, PKCE S256, a disposable certificate pinned to the browser test, and certificate validation for service readiness. All five roles signed in and out and lost authenticated access at logout. Each session cookie had Secure and HttpOnly flags. Direct local sign-in was disabled. No system trust setting was changed. The Render course demo has a separate direct-login configuration.

The brief's NFR-09 requires hourly backups during opening times and a pre-go-live restore. The Desktop scheduler and recovery evidence below cover those controlled checks. Off-host receipt and recovery are separate pilot operations checks.

### Follow-up on 7 December 2026

- **NFR-01:** The one-minute loopback HTTPS rehearsal completed with 500 synthetic users, 500 successful menu requests and 500 successful orders. Both p95 values were below 9 ms and the ledger and stock checks passed. The Windows task `CafeQuick-Desktop-Peak-20261208` prepares fresh data at 11:20 and measures 11:30–12:30 on 8 December. It writes the result to `Operations/pilot-evidence/peak-20261208.json`. The interactive Windows user must be signed in and the PC awake. The run exercises the isolated Desktop release. A passing full-hour report also removes Code Status from the Desktop README. The acceptance guide remains the location for Render availability evidence, and the 8 January availability report is still scheduled.
- **NFR-02:** The first Render window missed nearly six hours of observations because Windows Task Scheduler refused repeated launches. By 12:49 on 7 December, missing minutes limited the best possible full-window result to approximately 97.2%. The original observations remain in `render-availability-20261207.csv`. The replacement task, `CafeQuick-Render-Pilot-20261208`, runs a single sampling process per service day. A 12:50 service-hour test recorded a successful HTTPS response in 359 ms. The replacement window runs from 8 December through 7 January, with its report scheduled for 00:05 on 8 January. The new files are `render-availability-20261208.csv` and `render-availability-summary-20261208.txt`.
- **NFR-06:** Customer, kitchen and manager views have a pause/resume control for live updates. Edge verified keyboard activation, retained focus and an immediate refresh on resume. Chrome, Edge, Firefox and WebKit passed the accessibility and reflow suite after the change. The spoken screen-reader walkthrough remains open.
- **NFR-07:** The four-browser run includes WebKit and narrow desktop viewports. Actual Safari and physical phone remain open. An Apple device was unavailable.

### NFR-06 accessibility implementation and verification

Order confirmations and errors now use live regions that stay mounted in the accessibility tree. Ready-for-pickup notices have a dedicated live region that updates only when the message changes. The Edge keyboard and accessibility-tree walkthrough verified focus, a sign-in error, an order confirmation and a simulated pickup notice with a leading-zero code. Chrome, Edge, Firefox and WebKit passed keyboard navigation and reflow checks at 320, 360 and 1280 CSS pixels. The tested views produced 108 zero-violation axe scans. Spoken output in a screen reader was not verified.

### NFR-07 mobile compatibility implementation

The customer, staff and privacy pages now use a device-width viewport with Safari safe-area insets. The mobile cart, notifications and page content account for the home indicator and display cutouts. Touch inputs use 16 px text, date controls fit narrow layouts, and cart quantities request a numeric keyboard. The code changes are complete. Testing this revision in actual Safari and on a physical phone is deferred.

### Performance and data integrity

The PostgreSQL menu query now returns ordered JSON and the order endpoint applies the stock reservation, debit, order, lines, payment and audit record in a single database statement after acquiring the business and slot locks. SQLite continues to use the application transaction. An intermediate measurement on this PC recorded menu p95 of 0.951 s and order p95 of 2.975 s. One intermediate menu run later reached 1.045 s.

The final benchmark seeded 3,000 customers, 40 items and 1,500 historical orders in a fresh PostgreSQL schema per run. Each run launched 500 simultaneous authenticated menu requests and then 500 simultaneous order requests through the app, with the service clock fixed at 11:30.

| Run | Menu p95 | Order p95 | Successful responses | Under one second |
|---|---:|---:|---:|---:|
| 1 | 0.816 s | 0.878 s | 1,000/1,000 | 1,000/1,000 |
| 2 | 0.853 s | 0.939 s | 1,000/1,000 | 1,000/1,000 |
| 3 | 0.661 s | 0.888 s | 1,000/1,000 | 1,000/1,000 |

Every run verified 500 new orders, 500 new lines, 500 audit rows, stock reduced by 500, 2,000 payment rows including historical payments, and zero wallet discrepancies. These are local ASGI bursts. The pilot still needs a sustained measurement through its real network during 11:30–12:30.

### Identity, security and privacy

Edge signed in to the Desktop app through the local Keycloak test realm using authorization code with PKCE S256. The customer, kitchen, cashier, manager and admin each reached the expected role and lost access after logout. The regression suite also covers persistent revocation of a signed-out session and continued access for an independent login. The application records a digest of the revoked session identifier and cleans expired entries during logout.

Authenticated tests covered account ownership, role boundaries, session expiry and revocation, write-request protection, pickup limits, privacy response headers and wallet invariants. The dependency audit reported zero known advisories for the requirements it resolved. Bandit reported zero medium or high Backend findings. The low-severity token endpoint authentication finding concerns the public PKCE client. The release reviewer still needs evidence for the pilot issuer, certificate and redirect settings, operator privileges, deployment secrets, logging and incident response in the deployed environment.

For a real-user pilot, Catering and university finance/privacy owners need to name authorized operators, approve access and correction handling, approve the five-year finance retention and subsequent archival procedure, and approve the archive location, encryption-key custody and deletion schedule. Record the approver, date, policy reference and any conditions. The synthetic course demo uses direct sign-in. The proposed pilot uses OIDC only.

### Accessibility and browsers

Chrome 158.0.8127.108, Edge 158.0.4370.61, Firefox 159.0 and Playwright WebKit 27.2 passed the local browser suite at widths of 320, 360 and 1280 CSS pixels. It exercised all five role pages, customer sign-in, cart interaction, order history, wallet, privacy, skip links and keyboard tabs. The audited views produced zero axe WCAG 2.0/2.1 A/AA violations and passed horizontal reflow checks. An Edge keyboard-only order returned HTTP 201 with visible focus and a status announcement element. Separate checks covered 200% CSS zoom. A spoken screen-reader walkthrough, actual Safari and real-phone testing remain open. The course's five-participant usability exercise also requires participants.

### Availability, backups and recovery

The Desktop probe received a healthy HTTPS response from the hosted demo at 00:11 on 7 December in 329 ms. This sample fell outside service hours. For the one-month pilot, run the monitor from an independent host and report the completed working-day interval from 07:00 to 16:00. Missing samples count as unavailable. The reporting regression tests cover the exact 99.5% boundary, duplicate observations and timezone offsets.

A simulated service clock exercised the Desktop scheduler using real PostgreSQL dumps. It wrote one at 08:00 and one at 09:00 and skipped a duplicate check, closed hours and Friday. A clean fixture restored with 3,000 customers, 1,500 orders, 40 menu items, 3,000 wallets and 28,500,000 fils. Every wallet reconciled and stock stayed nonnegative. AES-256-GCM encryption and decryption reproduced the dump byte for byte. An unavailable source database returned failure. A separate older fixture failed reconciliation because each of its 3,000 wallet balances exceeded its ledger by 5,000 fils. Keep that fixture out of recovery acceptance.

The encrypted archive test used a second directory on this PC. For a pilot, mount the approved off-host filesystem, verify its remote identity and access controls, set `BACKUP_ARCHIVE_MOUNT` and `BACKUP_PUBLIC_CERT`, and run `docker compose -f compose.yaml -f compose.archive.yaml up -d --build --wait`. Keep the matching private key with the recovery operator. Verify hourly arrivals at the destination and rehearse restoring a downloaded copy. To recover, use `openssl cms -decrypt -binary -inform DER -in archive.cms -recip recipient.pem -inkey recovery-key.pem -out cafequick-recovered.dump` in a restricted recovery directory, then run the existing restore check. Archive rotation and key recovery require an approved operator policy. The native Desktop tests exercised the backup scripts. The new Compose archive overlay still needs a Docker-host test with the approved mount.


## Historical CI and deployment checks (2026-12-06)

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

| Data | Purpose and access |
|---|---|
| Name, email and role | Identify accounts and route access. Customers view their own account. Cashiers use an email to identify the recipient of a top-up. |
| Orders, pickup details and strikes | Fulfil orders and apply pickup rules. Customers view their own records. Kitchen and cashier views expose the details needed for their role. |
| Wallet transaction ledger | Record payments, refunds and top-ups. Customers view their own history. Finance operators need a separately authorized recovery and reconciliation process. |
| Session revocation and audit metadata | Support sign-out and accountability. The application stores revoked-session digests with expiry and restricts its audit view to admins. |
| Local password hashes | Used by direct sign-in for synthetic demo or development accounts. The course OIDC configuration relies on the identity provider. |

Keep finance transaction records for at least five years. PostgreSQL blocks transaction deletion, table truncation and changes to the wallet, amount, type, timestamp and reference. The focused regression test confirmed that attempted reference changes, deletion and truncation leave the original transaction intact. The full PostgreSQL suite passed 71 tests. Ledger rows stay available for wallet reconciliation. Finance must approve any archival or deletion procedure for older records before it is applied.

Use synthetic identities and transactions in the demo. Real-user use requires the university to approve the access and correction workflow, archival and deletion rules, backup handling and key custody. The ITCC publishes handling guidance for sensitive data. Its public guidance does not establish approval for this project. [JUST ITCC sensitive-data guidance](https://www.just.edu.jo/Centers/cic/Pages/service-details.aspx?CID=7&SID=34)


## OWASP release checklist (NFR-04)

Desktop release review on 7 December 2026, using a disposable database and a loopback HTTPS deployment with Keycloak. SQLite reported 71 passing tests and one PostgreSQL-only test skipped. The dependency audit reported zero known advisories in the resolved requirements. Bandit reported zero medium or high findings and one low finding for the public OIDC PKCE client configuration. The review below follows the [OWASP Top 10:2025](https://top10.owasp.org/2025/).

| Area | Desktop evidence and release follow-up |
|---|---|
| A01 · Broken access control | Authenticated regressions cover role restrictions, order ownership and wallet isolation. |
| A02 · Security misconfiguration | Security headers, hidden API docs and disabled direct sign-in in the HTTPS OIDC configuration were checked. Review proxy trust and private ports on the hosted deployment. |
| A03 · Software supply chain failures | Dependency advisory and Backend static checks ran on the Desktop release. Verify the installed dependency and image versions when deploying. |
| A04 · Cryptographic failures | The local deployment verified TLS, Secure and HttpOnly session cookies, logout and revocation. Encrypted recovery was exercised separately. Confirm hosted TLS and key custody at release. |
| A05 · Injection | Reviewed parameter binding in database operations and text escaping in rendered frontend content. The UI and API use a same-origin content security policy. |
| A06 · Insecure design | Regression evidence covers order capacity, stock, wallet accounting and pickup retry limits. |
| A07 · Authentication failures | All five roles signed in and out over HTTPS through the simulated OIDC provider with PKCE S256. |
| A08 · Software or data integrity failures | Transaction and ledger checks cover atomic writes, durable audit entries and preservation of finance history. |
| A09 · Security logging and alerting failures | Business audit and readiness checks are present. Verify incident alerting on the hosted deployment. |
| A10 · Mishandling of exceptional conditions | Validation responses return field locations, messages and types. A regression test verifies that invalid sign-in inputs are omitted. Readiness failures omit internal database details. |

The checks above cover the Desktop course release. Hosted release sign-off still needs deployment-specific evidence for proxy trust, TLS and key custody, installed image versions and incident alerting. The public demo was outside this assessment.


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
