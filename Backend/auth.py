"""OIDC sign-in and local demo accounts; application roles remain in the DB."""
import hashlib
import hmac
import os
import re
import secrets
import time
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from cafequick_db import (
    DEMO_MODE, AuditEntry, LocalCredential, RevokedSession, Role, TxKind, User, Wallet, WalletTransaction,
)

SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "http://localhost:8080/realms/cafequick").rstrip("/")
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "cafequick")
SESSION_SECONDS = 1800
LOCAL_HTTP = os.environ.get("CAFEQUICK_LOCAL_HTTP") == "1"
OIDC_SIGNUP = os.environ.get("CAFEQUICK_OIDC_SIGNUP") == "1"
DEMO_EMAIL_DOMAIN = "@cafequick.invalid"
DEMO_STARTING_BALANCE = 50_000
DEMO_PASSWORD = b"CafeQuick-Demo-Only-2026!"
DEMO_ACCOUNTS = {
    "student1@uni.edu": Role.customer,
    "kitchen@uni.edu": Role.kitchen,
    "cashier@uni.edu": Role.cashier,
    "manager@uni.edu": Role.manager,
    "admin@uni.edu": Role.admin,
}

oauth = OAuth()
oauth.register(
    name="campus",
    client_id=OIDC_CLIENT_ID,
    server_metadata_url=OIDC_ISSUER + "/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid profile email",
        "code_challenge_method": "S256",
        "token_endpoint_auth_method": "none",
    },
)


def session_email(request: Request) -> str:
    """Read the signed, time-limited session after authentication."""
    email = request.session.get("email")
    expires = request.session.get("expires", 0)
    if (
        not isinstance(email, str)
        or not isinstance(expires, (int, float))
        or expires <= time.time()
        or request.session.get("demo", False) is not DEMO_MODE
    ):
        request.session.clear()
        raise HTTPException(401, "Sign in to CafeQuick")
    # A cross-origin form cannot attach this header; no CORS permission is granted.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-CafeQuick-Request") != "1":
        raise HTTPException(403, "Missing CSRF protection header")
    return email


def revocation_key(request: Request) -> str:
    # Sessions issued before the per-login identifier expire after 30 minutes.
    sid = request.session.get("sid")
    if sid is None:
        sid = f"legacy:{request.session['email']}:{request.session['expires']}"
    return hashlib.sha256(sid.encode()).hexdigest()


def authenticated_user_query(request: Request):
    email = session_email(request)
    revoked = select(RevokedSession.key).where(RevokedSession.key == revocation_key(request)).exists()
    return select(User).where(User.email == email, ~revoked)


def provision_identity(db: Session, claims) -> User:
    """Require a verified email and assign new users only the customer role."""
    email = claims.get("email")
    if (
        claims.get("email_verified") is not True
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(email, str)
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
        or (not OIDC_SIGNUP and not email.lower().endswith("@uni.edu"))
    ):
        detail = "Verify your email before signing in" if OIDC_SIGNUP else "A verified university account is required"
        raise HTTPException(403, detail)
    email = email.strip().lower()
    # Concurrent first logins cannot create duplicate users or wallets.
    for attempt in range(2):
        try:
            with db.begin():
                user = db.scalar(select(User).where(User.email == email))
                if user is None:
                    name = str(claims.get("name") or email.split("@")[0])[:80]
                    user = User(name=name, email=email, role=Role.customer)
                    db.add(user)
                    db.flush()
                    db.add(AuditEntry(actor_id=user.id, action="ACCOUNT_CREATED", target=f"user:{user.id}"))
                if user.role == Role.customer and not db.scalar(select(Wallet).where(Wallet.user_id == user.id)):
                    db.add(Wallet(user_id=user.id, balance=0))
                return user
        except IntegrityError:
            if attempt:
                raise HTTPException(409, "Account provisioning conflict; please retry")


class LocalLogin(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr


class LocalRegistration(LocalLogin):
    name: str = Field(max_length=80)


def password_hash(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                          n=2**17, r=8, p=1, maxmem=256 * 1024**2).hex()


def start_session(request: Request, email: str):
    request.session.clear()
    request.session.update(email=email, expires=int(time.time()) + SESSION_SECONDS,
                           demo=DEMO_MODE, sid=secrets.token_urlsafe(32))


def create_account_wallet(db: Session, user: User):
    balance = DEMO_STARTING_BALANCE if DEMO_MODE else 0
    wallet = Wallet(user_id=user.id, balance=balance)
    db.add(wallet)
    if balance:
        db.flush()
        db.add(WalletTransaction(wallet_id=wallet.id, kind=TxKind.topup,
                                 amount=balance, reference="demo:opening"))


def provision_demo_account(db: Session, email: str, role: Role):
    for attempt in range(2):
        try:
            with db.begin():
                user = db.scalar(select(User).where(User.email == email))
                if user is None:
                    user = db.scalar(select(User).where(User.email == role.value + DEMO_EMAIL_DOMAIN))
                    if user is not None:
                        user.email = email
                if user is None:
                    user = User(name=f"Demo {role.value.title()}", email=email, role=role)
                    db.add(user)
                    db.flush()
                    if role == Role.customer:
                        create_account_wallet(db, user)
                    db.add(AuditEntry(actor_id=user.id, action="ACCOUNT_CREATED", target=f"user:{user.id}"))
                if user.role != role:
                    raise HTTPException(409, "Demo account has an unexpected role")
            return
        except IntegrityError:
            if attempt:
                raise HTTPException(409, "Demo account is being prepared. Please retry.")


def verify_customer_password(db: Session, email: str, password: str):
    if not 12 <= len(password) <= 128:
        raise HTTPException(401, "Wrong email or password")
    credential = db.scalar(select(LocalCredential).join(User).where(
        User.email == email, User.role == Role.customer
    ))
    digest = password_hash(password, credential.salt if credential else "0" * 32)
    if not credential or not hmac.compare_digest(digest, credential.password_hash):
        raise HTTPException(401, "Wrong email or password")


def install_local_accounts(app, get_db, get_engine):
    @app.on_event("startup")
    def create_local_credentials_table():
        LocalCredential.__table__.create(get_engine(), checkfirst=True)

    def check_request(request: Request):
        if not DEMO_MODE and request.url.hostname not in {"localhost", "127.0.0.1"}:
            raise HTTPException(404)
        if request.method == "POST" and request.headers.get("X-CafeQuick-Request") != "1":
            raise HTTPException(403, "Missing CSRF protection header")

    @app.get("/auth/local", dependencies=[Depends(check_request)])
    def local_available():
        return {"enabled": True}

    @app.post("/auth/local/register", status_code=201, dependencies=[Depends(check_request)])
    def register(request: Request, data: LocalRegistration, db: Session = Depends(get_db)):
        email = data.email.strip().lower()
        name = data.name.strip()
        if not name or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise HTTPException(422, "Enter a name and valid email address")
        if email.endswith(("@uni.edu", DEMO_EMAIL_DOMAIN)):
            raise HTTPException(422, "Use an email outside the reserved demo domains")
        password = data.password.get_secret_value()
        if not 12 <= len(password) <= 128:
            raise HTTPException(422, "Use a password between 12 and 128 characters")
        salt = secrets.token_hex(16)
        digest = password_hash(password, salt)
        try:
            with db.begin():
                user = User(name=name, email=email, role=Role.customer)
                db.add(user)
                db.flush()
                db.add(LocalCredential(user_id=user.id, salt=salt, password_hash=digest))
                create_account_wallet(db, user)
                db.add(AuditEntry(actor_id=user.id, action="ACCOUNT_CREATED", target=f"user:{user.id}"))
        except IntegrityError:
            raise HTTPException(409, "An account already uses that email")
        start_session(request, email)
        return {"status": "created"}

    @app.post("/auth/local/login", dependencies=[Depends(check_request)])
    def local_login(request: Request, data: LocalLogin, db: Session = Depends(get_db)):
        email = data.email.strip().lower()
        verify_customer_password(db, email, data.password.get_secret_value())
        start_session(request, email)
        return {"status": "signed_in"}


def install_auth(app, get_db, get_engine=None):
    if len(SESSION_SECRET) < 32:
        raise RuntimeError("Set SESSION_SECRET to a random value of at least 32 characters")
    for url in (PUBLIC_BASE_URL, OIDC_ISSUER):
        parsed = urlsplit(url)
        if parsed.scheme != "https" and not (
            LOCAL_HTTP and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
        ):
            raise RuntimeError("HTTPS required except explicit loopback development")
    if get_engine is not None:
        @app.on_event("startup")
        def create_revocation_table():
            RevokedSession.__table__.create(get_engine(), checkfirst=True)

    app.add_middleware(
        SessionMiddleware, secret_key=SESSION_SECRET, session_cookie="cq_session",
        max_age=SESSION_SECONDS, same_site="lax",
        https_only=urlsplit(PUBLIC_BASE_URL).scheme == "https",
    )
    if DEMO_MODE or (LOCAL_HTTP and urlsplit(PUBLIC_BASE_URL).hostname in {"localhost", "127.0.0.1"}):
        install_local_accounts(app, get_db, get_engine)

    @app.get("/auth/options")
    def auth_options():
        return {"demo": DEMO_MODE, "oidc_signup": OIDC_SIGNUP and not DEMO_MODE}

    @app.post("/auth/demo/login")
    def demo_login(data: LocalLogin, request: Request, db: Session = Depends(get_db)):
        if not DEMO_MODE:
            raise HTTPException(404)
        if request.headers.get("X-CafeQuick-Request") != "1":
            raise HTTPException(403, "Missing CSRF protection header")
        email = data.email.strip().lower()
        role = DEMO_ACCOUNTS.get(email)
        password = data.password.get_secret_value()
        if role is None:
            verify_customer_password(db, email, password)
        else:
            if not hmac.compare_digest(password.encode(), DEMO_PASSWORD):
                raise HTTPException(401, "Wrong email or password")
            provision_demo_account(db, email, role)
        start_session(request, email)
        return {"status": "signed_in"}

    @app.get("/auth/login")
    async def login(request: Request, signup: bool = False):
        if DEMO_MODE:
            return RedirectResponse("/", status_code=303)
        request.session.clear()
        # Authlib generates state, nonce and PKCE verifier and keeps them in the signed session.
        try:
            parameters = {"screen_hint": "signup"} if OIDC_SIGNUP and signup else {}
            return await oauth.campus.authorize_redirect(
                request, PUBLIC_BASE_URL + "/auth/callback", prompt="login", **parameters
            )
        except Exception:
            request.session.clear()
            raise HTTPException(503, "University sign-in unavailable")

    @app.get("/auth/callback")
    async def callback(request: Request, db: Session = Depends(get_db)):
        if DEMO_MODE:
            return RedirectResponse("/", status_code=303)
        try:
            # Authlib checks state, exchanges the authorization code using PKCE and
            # verifies the ID token signature, issuer, audience, expiry and nonce.
            token = await oauth.campus.authorize_access_token(request)
        except Exception:
            request.session.clear()
            raise HTTPException(401, "University sign-in failed")
        request.session.clear()
        claims = token.get("userinfo")
        if not token.get("id_token") or not claims:
            raise HTTPException(401, "Missing verified identity")
        user = provision_identity(db, claims)
        # Do not put access tokens, ID tokens or passwords in browser cookies.
        start_session(request, user.email)
        destination = "/index.html" if user.role == Role.customer else "/staff.html"
        return RedirectResponse(destination, status_code=303, headers={"Cache-Control": "no-store"})

    @app.post("/auth/logout")
    def logout(request: Request, db: Session = Depends(get_db)):
        session_email(request)
        # Identical concurrent logouts may safely commit the same revocation.
        with db.begin():
            db.execute(delete(RevokedSession).where(RevokedSession.expires <= int(time.time())))
            insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            statement = insert(RevokedSession).values(key=revocation_key(request), expires=request.session["expires"])
            db.execute(statement.on_conflict_do_nothing(index_elements=["key"]))
        request.session.clear()
        return {"status": "signed_out"}
