# CafeQuick acceptance evidence

Current Desktop acceptance results, including the 7 December performance, identity, browser and recovery runs, are in the [NFR acceptance guide](../Operations/NFR_ACCEPTANCE.md#desktop-verification-on-7-december-2026).

## Historical run on 5 December 2026

Run on 2026-12-05 for `feature/fr-01-oidc`, based on `ec5b436` (verified as PR #2's head before the run). The course brief sets at least 70% backend statement coverage and requires 95% of menu and ordering requests to complete in under one second with 500 concurrent users.

## Automated regression and data integrity

| Environment | Result | Backend statements | Runtime |
| --- | --- | --- | --- |
| SQLite, Python 3.12.16 | 58 passed, 98 warnings | 443/472 (94%) | 17.46 s |
| PostgreSQL 17.6, Python 3.12.16 | 58 passed, 98 warnings | 445/472 (94%) | 14.53 s |

Both suites used disposable data and mocked OIDC in automated provider tests. The PostgreSQL fixture isolated each test in its own schema. Both engines passed the slot capacity, competing orders, last-stock and last-wallet-balance tests. PostgreSQL used the application's shared transaction advisory lock. Deprecation warnings remain in the HTTP client integrations, FastAPI lifecycle hooks and test-side SQLModel queries.

A native PostgreSQL custom-format dump restored into a fresh database. Source and restore matched on 3,000 users, 40 menu items, 3,000 wallets, 500 orders and 14,750,000 fils in total wallet balances. Hourly scheduling and a pilot recovery drill remain open.

## Functional acceptance

Microsoft Edge ran against the loopback app and Keycloak 26.8.2 with a simulated campus realm. The browser app used a disposable SQLite database and a frozen service clock. The test confirmed that the new customer was absent before the first login and had exactly one zero-balance wallet after two logins.

| Requirement | Observed evidence |
| --- | --- |
| FR-01 | Browser OIDC login and correct screen for customer, kitchen, cashier, manager and admin. New customer provisioning, repeated login, app logout and unauthenticated denial passed. |
| FR-02, FR-14 | Browser manager created and repriced an item, toggled stock, and confirmed customer visibility and the allergen tag. |
| FR-03, FR-04, FR-05, FR-10 | Browser order placement, debit, cancellation, refund and stock restoration. Automated tests covered slot limits, validation, insufficient funds and concurrent depletion. |
| FR-06, FR-07 | Browser kitchen progression, ready notice by polling and after reload, code privacy from kitchen, incorrect and correct codes, and repeat pickup rejection. Automated tests covered expiry and throttling. |
| FR-08, FR-09 | Frozen-clock tests checked expiry, retained payment, strike creation and ordering block. |
| FR-11, FR-12, FR-13, FR-16 | Browser daily report, withdrawal and cancellation of placed orders, preserved preparing order, cashier top-up, admin audit and denial for unauthorized roles. Detailed report and wallet rules also ran in the regression suite. |
| FR-15 | Loyalty points deferred from the MVP. |

The regression suite checked invalid identities, corrupted or missing sessions, cross-site write protection, role enforcement and HTTPS cookie flags. The HTTPS cookie now keeps `Secure` even when loopback HTTP is enabled for the identity provider. Live public TLS, full OWASP review, WCAG, availability and the required cross-browser and mobile matrix remain open.

## Local performance benchmark

Two independent bursts of 500 concurrent in-process HTTP requests against one FastAPI app and loopback PostgreSQL 17.6. The database started with 3,000 synthetic customers and 40 items. The app clock was fixed at 11:30 Jordan time. Synthetic signed sessions excluded login time. Order slots spanned three working days so all 500 orders could succeed within the 20-per-slot rule.

| Route | Successful responses | Under 1 second | p95 |
| --- | ---: | ---: | ---: |
| GET /menu | 500/500 | 278/500 | 1.184 s |
| POST /orders | 500/500 | 8/500 | 4.368 s |

Both bursts missed the one-second target. This was a short local benchmark without network/TLS overhead, sustained lunch traffic or the brief's 1,500 historical orders per day. The shared write lock is a candidate for profiling.

## Free hosting assessment

- **Private class demo:** Tailscale Serve can provide HTTPS on an authorized tailnet while keeping PostgreSQL private. It requires a signed-in tailnet and enrolled reviewer devices. The host must stay online. Funnel is available for public access, which would require a hardened realm and public access controls. [Tailscale documentation](https://tailscale.com/docs/features/tailscale-funnel)
- **Hosted stack:** OCI Always Free Ampere can fit FastAPI, Keycloak and PostgreSQL on one VM with an HTTPS reverse proxy. Capacity depends on the home region, an authenticated tenancy is required, and idle instances can be reclaimed. [OCI Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- **Other options:** Cloudflare Quick Tunnels offer temporary HTTPS URLs and no uptime guarantee. Named tunnels need a Cloudflare-managed domain for a published hostname. Render's free compute sleeps and its free PostgreSQL expires after 30 days. GitHub Pages hosts static files only. [Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) · [Named tunnels](https://developers.cloudflare.com/tunnel/get-started/) · [Render free services](https://render.com/docs/free) · [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

No external deployment was provisioned. This environment had no configured hosting account, enrolled tailnet or managed domain. A public demo requires stable HTTPS app and issuer addresses, an exact OIDC callback, unique demo accounts and secrets, a protected Keycloak administration interface, and a private database. The development realm stayed on loopback.
