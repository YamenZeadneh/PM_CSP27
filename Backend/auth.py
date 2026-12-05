"""FR-01: simulated campus OIDC with Keycloak; application roles remain in the DB."""
import os
import time
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from cafequick_db import AuditEntry, Role, User, Wallet

SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "http://localhost:8080/realms/cafequick").rstrip("/")
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "cafequick")
SESSION_SECONDS = 1800
LOCAL_HTTP = os.environ.get("CAFEQUICK_LOCAL_HTTP") == "1"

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
    """Only trust the signed, time-limited session created after verified OIDC."""
    email = request.session.get("email")
    expires = request.session.get("expires", 0)
    if not isinstance(email, str) or not isinstance(expires, (int, float)) or expires <= time.time():
        request.session.clear()
        raise HTTPException(401, "Sign in through university SSO")
    # A cross-origin form cannot attach this header; no CORS permission is granted.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-CafeQuick-Request") != "1":
        raise HTTPException(403, "Missing CSRF protection header")
    return email


def provision_identity(db: Session, claims) -> User:
    """Link only verified test-university emails. Never derive a staff role from input."""
    email = claims.get("email")
    if (
        claims.get("email_verified") is not True
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(email, str)
        or not email.lower().endswith("@uni.edu")
    ):
        raise HTTPException(403, "A verified university account is required")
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


def install_auth(app, get_db):
    if len(SESSION_SECRET) < 32:
        raise RuntimeError("Set SESSION_SECRET to a random value of at least 32 characters")
    for url in (PUBLIC_BASE_URL, OIDC_ISSUER):
        parsed = urlsplit(url)
        if parsed.scheme != "https" and not (
            LOCAL_HTTP and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
        ):
            raise RuntimeError("HTTPS required except explicit loopback development")
    app.add_middleware(
        SessionMiddleware, secret_key=SESSION_SECRET, session_cookie="cq_session",
        max_age=SESSION_SECONDS, same_site="lax",
        https_only=urlsplit(PUBLIC_BASE_URL).scheme == "https",
    )

    @app.get("/auth/login")
    async def login(request: Request):
        request.session.clear()
        # Authlib generates state, nonce and PKCE verifier and keeps them in the signed session.
        try:
            return await oauth.campus.authorize_redirect(
                request, PUBLIC_BASE_URL + "/auth/callback", prompt="login"
            )
        except Exception:
            request.session.clear()
            raise HTTPException(503, "University sign-in unavailable")

    @app.get("/auth/callback")
    async def callback(request: Request, db: Session = Depends(get_db)):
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
        request.session.update(email=user.email, expires=int(time.time()) + SESSION_SECONDS)
        destination = "/index.html" if user.role == Role.customer else "/staff.html"
        return RedirectResponse(destination, status_code=303, headers={"Cache-Control": "no-store"})

    @app.post("/auth/logout")
    def logout(request: Request):
        session_email(request)
        request.session.clear()
        return {"status": "signed_out"}
