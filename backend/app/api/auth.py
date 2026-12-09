from collections import defaultdict, deque
from datetime import timedelta
from hmac import compare_digest
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import access_identity, access_token, password_matches, passwords, refresh_digest
from app.database import get_db
from app.models import AuthSession, User, utcnow
from app.schemas.auth import Login, PasswordChange, Profile, ProfileUpdate, Register, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
Db = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)
COOKIE = "askmydocs_refresh"


class AuthRateLimiter:
    def __init__(self):
        self.events = defaultdict(deque)
        self.lock = Lock()

    def check(self, bucket, limit):
        now = monotonic()
        with self.lock:
            if len(self.events) >= 2048:
                self.events = defaultdict(deque, {key: queue for key, queue in self.events.items()
                                                   if queue and queue[-1] > now - 60})
            if len(self.events) >= 2048 and bucket not in self.events:
                raise HTTPException(429, "Too many requests. Try again in a minute.", headers={"Retry-After": "60"})
            queue = self.events[bucket]
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if len(queue) >= limit:
                raise HTTPException(429, "Too many attempts. Try again in a minute.", headers={"Retry-After": "60"})
            queue.append(now)


def protect_session_request(request: Request):
    origin = request.headers.get("origin")
    if request.headers.get("x-askmydocs-session") != "1" or (
        origin and origin not in request.app.state.settings.cors_origins and origin != str(request.base_url).rstrip("/")
    ):
        raise HTTPException(403, "Session request rejected.")


def limit(request, operation, quota=15):
    ip = getattr(request.state, "release_ip", None) or (request.client.host if request.client else "unknown")
    request.app.state.auth_limits.check((ip, operation), quota)


def limit_ai(request, owner):
    settings = request.app.state.settings
    if settings.app_env == "production":
        limiter = request.app.state.ai_limits
        limiter.check(owner, settings.ai_requests_per_minute)
        limiter.check("global", settings.ai_requests_global_per_minute)


def unauthorized(detail="Sign in to continue."):
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def current_user(request: Request, db: Db,
                 credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    if credentials is None:
        raise unauthorized()
    try:
        user_id, session_id = access_identity(request.app.state.settings, request.app.state.jwt_secret,
                                              credentials.credentials)
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized("Session expired or invalid.") from None
    user = db.scalar(select(User).join(AuthSession, AuthSession.user_id == User.id).where(
        User.id == user_id, AuthSession.id == session_id, AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > utcnow(),
    ))
    if user is None:
        raise unauthorized("Session expired or invalid.")
    if request.app.state.settings.vercel_production:
        from app.services.release_admission import require_admission
        request.app.state.auth_limits.check(("user", user.id), request.app.state.settings.release_user_requests_per_minute)
        if request.url.path not in {"/api/release/consent", "/api/auth/me"}:
            require_admission(db, user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def set_refresh(response, request, token, expires_at):
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(COOKIE, token, path="/api/auth", httponly=True, samesite="lax",
                        secure=request.app.state.settings.refresh_cookie_secure,
                        max_age=max(0, int((expires_at - utcnow()).total_seconds())))


def clear_refresh(response, request):
    response.delete_cookie(COOKIE, path="/api/auth", httponly=True, samesite="lax",
                           secure=request.app.state.settings.refresh_cookie_secure)


def issue_response(request, user, session):
    return TokenResponse(user=Profile.model_validate(user), access_token=access_token(
        request.app.state.settings, request.app.state.jwt_secret, user.id, session.id))


def read_refresh(request, db):
    raw = request.cookies.get(COOKIE, "")
    prefix, separator, secret = raw.partition(".")
    if not separator or not 32 <= len(secret) <= 128:
        return None
    try:
        session_id = UUID(prefix)
    except ValueError:
        return None
    session = db.scalar(select(AuthSession).where(AuthSession.id == session_id).with_for_update())
    if (session is None or session.revoked_at is not None or session.expires_at <= utcnow()
            or not compare_digest(session.refresh_hash, refresh_digest(raw))):
        return None
    return session


@router.post("/register", status_code=201, response_model=Profile, dependencies=[Depends(protect_session_request)])
def register(body: Register, request: Request, db: Db):
    limit(request, "register")
    user = User(full_name=body.full_name, email=body.email.lower(), password_hash="")
    if not request.app.state.settings.vercel_production:
        user.password_hash = passwords.hash(body.password)
    db.add(user)
    try:
        if request.app.state.settings.vercel_production:
            from app.services.release_admission import enroll
            with db.no_autoflush:
                enroll(db, user, body, request.app.state.settings)
            user.password_hash = passwords.hash(body.password)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That email address is already registered.") from None
    return user


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(protect_session_request)])
def login(body: Login, request: Request, response: Response, db: Db):
    limit(request, "login")
    if request.app.state.settings.vercel_production:
        request.app.state.auth_limits.check(("login-account", body.email.lower()), 10)
    user = db.scalar(select(User).where(User.email == body.email.lower()).with_for_update())
    encoded = user.password_hash if user else request.app.state.dummy_password_hash
    if not password_matches(encoded, body.password) or user is None:
        raise unauthorized("Invalid email or password.")
    if passwords.check_needs_rehash(encoded):
        user.password_hash = passwords.hash(body.password)
    session_id = uuid4()
    raw = f"{session_id}.{token_urlsafe(48)}"
    session = AuthSession(id=session_id, user_id=user.id, refresh_hash=refresh_digest(raw),
                          expires_at=utcnow() + timedelta(days=request.app.state.settings.refresh_token_expire_days))
    db.add(session)
    db.commit()
    set_refresh(response, request, raw, session.expires_at)
    return issue_response(request, user, session)


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(protect_session_request)])
def refresh(request: Request, response: Response, db: Db):
    limit(request, "refresh", 60)
    session = read_refresh(request, db)
    if session is None:
        raise unauthorized("Session expired or invalid.")
    user = db.get(User, session.user_id)
    raw = f"{session.id}.{token_urlsafe(48)}"
    session.refresh_hash = refresh_digest(raw)
    db.commit()
    set_refresh(response, request, raw, session.expires_at)
    return issue_response(request, user, session)


@router.post("/logout", status_code=204, dependencies=[Depends(protect_session_request)])
def logout(request: Request, response: Response, db: Db):
    limit(request, "logout", 60)
    session = read_refresh(request, db)
    if session:
        session.revoked_at = utcnow()
        db.commit()
    clear_refresh(response, request)


@router.get("/me", response_model=Profile)
def me(user: CurrentUser):
    return user


@router.patch("/me", response_model=Profile)
def update_profile(body: ProfileUpdate, user: CurrentUser, db: Db):
    user.full_name = body.full_name
    db.commit()
    return user


@router.post("/change-password", status_code=204, dependencies=[Depends(protect_session_request)])
def change_password(body: PasswordChange, user: CurrentUser, request: Request, response: Response, db: Db):
    limit(request, "change-password")
    locked = db.scalar(select(User).where(User.id == user.id).with_for_update()
                       .execution_options(populate_existing=True))
    if not password_matches(locked.password_hash, body.current_password):
        raise HTTPException(400, "Current password is incorrect.")
    locked.password_hash = passwords.hash(body.password)
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    db.commit()
    clear_refresh(response, request)
