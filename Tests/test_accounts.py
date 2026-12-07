"""FR-01 security and wallet provisioning tests (mock provider exchange)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from Backend import auth, main
from cafequick_db import Role, User, Wallet, WalletTransaction
from conftest import H, balance_and_ledger, make_user


def mock_identity(monkeypatch, **claims):
    async def exchange(request):
        return {"id_token": "mock-verified-token", "userinfo": claims}
    monkeypatch.setattr(auth.oauth.campus, "authorize_access_token", exchange)


def test_oidc_first_login_creates_customer_and_zero_wallet(engine, client, monkeypatch):
    mock_identity(monkeypatch, sub="new-id", email="New@uni.edu", email_verified=True,
                  name="New Student", role="admin")
    response = client.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/index.html"
    me = client.get("/me").json()
    assert (me["role"], me["email"], me["balance"]) == ("customer", "new@uni.edu", 0)
    assert balance_and_ledger(engine, me["id"]) == (0, 0)
    assert client.get("/auth/callback", follow_redirects=False).status_code == 303
    with Session(engine) as db:
        assert len(db.exec(select(User).where(User.email == "new@uni.edu")).all()) == 1
        assert len(db.exec(select(Wallet).where(Wallet.user_id == me["id"])).all()) == 1


@pytest.mark.parametrize("role", list(Role))
def test_existing_role_is_from_database(engine, client, monkeypatch, role):
    make_user(engine, "test@uni.edu", role)
    mock_identity(monkeypatch, sub="existing", email="test@uni.edu", email_verified=True, role="admin")
    response = client.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == ("/index.html" if role == Role.customer else "/staff.html")
    assert client.get("/me").json()["role"] == role.value


@pytest.mark.parametrize("email,verified", [("bad@uni.edu", False), ("bad@other.edu", True)])
def test_untrusted_identity_denied(client, monkeypatch, email, verified):
    mock_identity(monkeypatch, sub="bad", email=email, email_verified=verified)
    assert client.get("/auth/callback", follow_redirects=False).status_code == 403
    assert client.get("/me").status_code == 401


def test_failed_oidc_exchange_denied(client, monkeypatch):
    async def reject(request):
        raise ValueError("invalid token or state")
    monkeypatch.setattr(auth.oauth.campus, "authorize_access_token", reject)
    assert client.get("/auth/callback", follow_redirects=False).status_code == 401


def test_forged_header_tampered_cookie_and_csrf_rejected(engine, client):
    make_user(engine, "admin@uni.edu", Role.admin)
    assert client.get("/me", headers={"X-User-Email": "admin@uni.edu"}).status_code == 401
    assert client.get("/me", headers={"Cookie": H("admin@uni.edu")["Cookie"] + "bad"}).status_code == 401
    assert client.post("/admin/run-uncollected-job", headers={"Cookie": H("admin@uni.edu")["Cookie"]}).status_code == 403
    assert client.post("/signup", json={"email": "fake@uni.edu", "initial_balance": 10000}).status_code in (404, 405)


def test_logout_clears_session(engine, client, monkeypatch):
    mock_identity(monkeypatch, sub="student", email="student@uni.edu", email_verified=True)
    assert client.get("/auth/callback", follow_redirects=False).status_code == 303
    assert client.get("/me").status_code == 200
    original_cookie = client.cookies.get("cq_session")
    second_device = TestClient(main.app)
    assert second_device.get("/auth/callback", follow_redirects=False).status_code == 303
    assert client.post("/auth/logout", headers={"X-CafeQuick-Request": "1"}).status_code == 200
    assert client.get("/me").status_code == 401
    assert client.get("/me", cookies={"cq_session": original_cookie}).status_code == 401
    assert second_device.get("/me").status_code == 200
    assert client.get("/auth/callback", follow_redirects=False).status_code == 303
    assert client.get("/me").status_code == 200


def test_https_session_cookie_stays_secure_with_loopback_opt_in(engine, monkeypatch):
    monkeypatch.setattr(auth, "PUBLIC_BASE_URL", "https://cafequick.example")
    monkeypatch.setattr(auth, "LOCAL_HTTP", True)
    mock_identity(monkeypatch, sub="secure", email="secure@uni.edu", email_verified=True)

    def get_db():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    auth.install_auth(app, get_db)
    with TestClient(app, base_url="https://cafequick.example") as client:
        response = client.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 303
    assert "secure" in response.headers["set-cookie"].lower().split("; ")[1:]


def test_local_registration_and_password_sign_in(engine):
    credentials = {"email": "student@example.com", "password": "test-password-2026"}
    registration = {**credentials, "name": "Demo Student", "role": "admin", "balance": 1000}
    headers = {"X-CafeQuick-Request": "1"}
    with TestClient(main.app, base_url="http://localhost:8000") as client:
        assert client.post("/auth/local/register", json=registration).status_code == 403
        assert client.post("/auth/local/register", json={**registration, "email": "admin@uni.edu"},
                           headers=headers).status_code == 422
        assert client.post("/auth/local/register", json=registration, headers=headers).status_code == 201
        account = client.get("/me").json()
        assert account["role"] == "customer"
        assert account["balance"] == 0
        assert client.post("/auth/logout", headers=headers).status_code == 200
        assert client.post("/auth/local/login", json={**credentials, "password": "incorrect-password"},
                           headers=headers).status_code == 401
        assert client.post("/auth/local/login", json=credentials, headers=headers).status_code == 200
        assert client.get("/me").json()["id"] == account["id"]
        assert client.post("/auth/local/register", json=registration, headers=headers).status_code == 409


def test_only_demo_customers_receive_one_opening_credit(engine, client, monkeypatch):
    headers = {"X-CafeQuick-Request": "1"}
    login_url = "/auth/demo/login"
    admin = {"email": "admin@uni.edu", "password": "CafeQuick-Demo-Only-2026!"}
    assert client.post(login_url, json=admin, headers=headers).status_code == 404
    monkeypatch.setattr(auth, "DEMO_MODE", True)
    assert client.post(login_url, json=admin).status_code == 403
    assert client.post(login_url, json={**admin, "password": "wrong"}, headers=headers).status_code == 401
    assert client.post("/auth/demo/admin", headers=headers).status_code in (404, 405)
    assert client.get("/auth/options").json() == {"demo": True, "oidc_signup": False}
    for email, role in auth.DEMO_ACCOUNTS.items():
        login = {**admin, "email": email}
        assert client.post(login_url, json=login, headers=headers).status_code == 200
        me = client.get("/me").json()
        assert me["email"] == email
        assert me["role"] == role.value
        if role != Role.customer:
            assert me["balance"] == 0
            assert client.get("/wallet/history").status_code == 403
            with Session(engine) as db:
                assert db.exec(select(Wallet).where(Wallet.user_id == me["id"])).first() is None
            continue
        assert me["balance"] == 50_000
        assert balance_and_ledger(engine, me["id"]) == (50_000, 50_000)
        assert client.post(login_url, json=login, headers=headers).status_code == 200
        with Session(engine) as db:
            wallet = db.exec(select(Wallet).where(Wallet.user_id == me["id"])).one()
            entries = db.exec(select(WalletTransaction).where(WalletTransaction.wallet_id == wallet.id)).all()
            assert len(entries) == 1


def test_existing_staff_wallet_is_not_exposed(engine, client):
    staff_id = make_user(engine, "manager@uni.edu", Role.manager, balance=50_000)
    headers = H("manager@uni.edu")
    assert client.get("/me", headers=headers).json()["balance"] == 0
    assert client.get("/wallet/history", headers=headers).status_code == 403
    assert balance_and_ledger(engine, staff_id) == (50_000, 50_000)


def test_demo_login_preserves_existing_account_and_wallet(engine, client, monkeypatch):
    monkeypatch.setattr(auth, "DEMO_MODE", True)
    customer_id = make_user(engine, "customer@cafequick.invalid", balance=47_500)
    response = client.post("/auth/demo/login", headers={"X-CafeQuick-Request": "1"}, json={
        "email": " STUDENT1@uni.edu ", "password": "CafeQuick-Demo-Only-2026!",
    })
    assert response.status_code == 200
    me = client.get("/me").json()
    assert (me["email"], me["id"], me["balance"]) == ("student1@uni.edu", customer_id, 47_500)
    assert balance_and_ledger(engine, customer_id) == (47_500, 47_500)


def test_demo_customer_signup_and_returning_login(engine, client, monkeypatch):
    monkeypatch.setattr(auth, "DEMO_MODE", True)
    headers = {"X-CafeQuick-Request": "1"}
    account = {"name": "New customer", "email": "new@example.com", "password": "correct-horse-2026"}
    assert client.get("/auth/local").status_code == 200
    assert client.post("/auth/local/register", json=account).status_code == 403
    assert client.post("/auth/local/register", json={**account, "email": "admin@uni.edu"},
                       headers=headers).status_code == 422
    assert client.post("/auth/local/register", json=account, headers=headers).status_code == 201
    me = client.get("/me").json()
    assert (me["role"], me["balance"]) == ("customer", 50_000)
    assert balance_and_ledger(engine, me["id"]) == (50_000, 50_000)
    assert client.post("/auth/local/register", json=account, headers=headers).status_code == 409
    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.post("/auth/demo/login", json=account, headers=headers).status_code == 200
    assert client.get("/me").json()["id"] == me["id"]
