# FR-01 — Local OIDC test provider

Run from repository root (Linux/macOS/Git Bash):

```sh
python -m pip install -r requirements.txt
docker compose -f Identity/compose.yaml up -d
# Wait for http://localhost:8080/realms/cafequick/.well-known/openid-configuration to respond.
# Use an existing database if it contains project data; seed ONLY a disposable database.
python Database/cafequick_db.py
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CAFEQUICK_LOCAL_HTTP=1
export PUBLIC_BASE_URL=http://localhost:8000
export OIDC_ISSUER=http://localhost:8080/realms/cafequick
python -m uvicorn Backend.main:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000/. Use student1@uni.edu or kitchen@uni.edu,
cashier@uni.edu, manager@uni.edu, admin@uni.edu (all use the **local test-only**
password CafeQuick-Demo-Only-2026!). The provider holds credentials, not CafeQuick.
Seed the local DB before testing staff roles. The realm is closed to public registration.

For the loopback demo, the customer page also supports **Create account** and email/password
sign-in. Use a non-university email address and a password of at least 12 characters.
New accounts get customer access and a zero-balance wallet. Staff use Keycloak.

## Acceptance and verification (PMP 4, 5, 12, 16)

- FR-01: sign in through Keycloak with each role; check the correct page and role.
- FR-01: first-time verified customer gets exactly one zero-balance wallet; repeat
  login preserves the wallet and ledger. Provision a new test account in Keycloak
  to demonstrate this; keep email unique and verified.
- NFR-03: an unauthenticated request, forged email header or tampered session
  must fail. Customer cannot invoke kitchen/cashier/manager/admin endpoints.
- FR-13: customer cannot self-fund; only a cashier can top up a wallet.
- Sign out clears the local session; next login prompts for credentials.
- Run `pytest Tests --cov=Backend`. Tests mock the external provider exchange;
  separately run the real browser flow and save evidence. No claim of passing
  tests or successful live OIDC integration until executed.

ADR: use Authlib authorization code flow with PKCE and validated ID tokens,
signed HttpOnly same-origin sessions with a 30-minute absolute lifetime,
roles from the application DB, and verified unique test-realm email mapping
(the test realm administrator is trusted to manage identity and emails).
No access/ID token is kept in the app cookie. The cookie is signed, not encrypted;
only email and expiry are stored after login. Local logout clears the browser
cookie; previously copied cookies can remain valid until expiry. Pilot deployment
requires HTTPS at both hosts, a unique session secret, production Keycloak
configuration, real TLS proxy setup and appropriate session revocation policy.
Do not deploy the local test realm or its known passwords publicly.

Official documentation: https://docs.authlib.org/en/stable/oauth2/client/web/
and https://www.keycloak.org/server/importExport

AI declaration (course appendix): ChatGPT used to draft OIDC integration,
frontend changes, tests, test realm and setup documentation. Group must review,
run tests and record the actual evidence and changes before claiming completion.
