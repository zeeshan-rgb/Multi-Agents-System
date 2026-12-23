"""Registration, sign-in and password recovery.

Registration and recovery share one mechanism: a one-time emailed link that sets the password.
Nobody can choose a password for an address they do not control, and neither endpoint
reveals whether an address has an account.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, SecretStr, StringConstraints
from sqlalchemy import Connection, text

from abp.core.config import Settings
from abp.core.mail import Mailer
from abp.core.ratelimit import limit
from abp.core.security import hasher, new_token, token_hash, verify_password
from abp.permissions import AppSettings, Db, User, client_ip, cookie_name, public

router = APIRouter(tags=["accounts"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class EmailIn(BaseModel):
    email: EmailStr


class SetPasswordIn(BaseModel):
    token: Annotated[str, StringConstraints(max_length=200)]
    password: SecretStr
    display_name: Name | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: SecretStr


class UserOut(BaseModel):
    id: UUID
    email: str
    display_name: str


def _log(conn: Connection, user_id: UUID | None, event: str, ip: str | None) -> None:
    conn.execute(
        text("INSERT INTO auth_events (user_id, event, ip) VALUES (:u, :e, :ip)"),
        {"u": user_id, "e": event, "ip": ip},
    )


def _new_link(conn: Connection, user_id: UUID, settings: Settings, *, new_account: bool) -> str:
    token = new_token()
    conn.execute(
        text(
            "INSERT INTO account_tokens (user_id, token_hash, expires_at) "
            "VALUES (:u, :h, now() + make_interval(mins => :m))"
        ),
        {"u": user_id, "h": token_hash(token), "m": settings.link_minutes},
    )
    # The token goes after '#', which browsers do not send to servers or in the Referer header.
    page = "set-password?new=1" if new_account else "set-password"  # new accounts also need a name
    return f"{settings.web_origin}/{page}#token={token}"


@router.post("/auth/register", status_code=202, dependencies=[Depends(public)])
def register(body: EmailIn, request: Request, db: Db, settings: AppSettings, tasks: BackgroundTasks) -> None:
    ip = client_ip(request)
    limit(db, "register-ip", ip or "unknown", times=20, minutes=60)
    limit(db, "link-email", body.email, times=5, minutes=60)
    mailer: Mailer = request.app.state.mailer
    with db.accounts() as conn:
        conn.execute(
            text("INSERT INTO users (email, display_name) VALUES (:e, '') ON CONFLICT (email) DO NOTHING"),
            {"e": body.email},
        )
        user = conn.execute(
            text(
                "SELECT id, email, password_hash IS NOT NULL AS active, disabled_at FROM users WHERE email = :e"
            ),
            {"e": body.email},
        ).one()
        _log(conn, user.id, "register_requested", ip)
        if user.disabled_at:
            return
        if user.active:
            subject = "You already have an account"
            message = f"Someone tried to register with this address. Sign in at {settings.web_origin}/login"
        else:
            subject = "Finish creating your account"
            message = f"Choose a password: {_new_link(conn, user.id, settings, new_account=True)}"
    tasks.add_task(mailer.send, user.email, subject, message)


@router.post("/auth/password-reset", status_code=202, dependencies=[Depends(public)])
def request_reset(
    body: EmailIn, request: Request, db: Db, settings: AppSettings, tasks: BackgroundTasks
) -> None:
    ip = client_ip(request)
    limit(db, "reset-ip", ip or "unknown", times=20, minutes=60)
    limit(db, "link-email", body.email, times=5, minutes=60)
    mailer: Mailer = request.app.state.mailer
    with db.accounts() as conn:
        user = conn.execute(
            text(
                "SELECT id, email, password_hash IS NOT NULL AS active FROM users "
                "WHERE email = :e AND disabled_at IS NULL"
            ),
            {"e": body.email},
        ).one_or_none()
        if user is None:
            return
        _log(conn, user.id, "reset_requested", ip)
        link = _new_link(conn, user.id, settings, new_account=not user.active)
    tasks.add_task(mailer.send, user.email, "Choose a new password", f"Choose a new password: {link}")


@router.post("/auth/set-password", status_code=204, dependencies=[Depends(public)])
def set_password(body: SetPasswordIn, request: Request, db: Db) -> None:
    ip = client_ip(request)
    limit(db, "set-password-ip", ip or "unknown", times=30, minutes=60)
    password = body.password.get_secret_value()
    if not 12 <= len(password) <= 128:
        raise HTTPException(422, "Use a password of 12 to 128 characters.")
    with db.accounts() as conn:
        user_id = conn.execute(
            text(
                "UPDATE account_tokens t SET used_at = now() FROM users u "
                "WHERE t.token_hash = :h AND t.used_at IS NULL AND t.expires_at > now() "
                "AND u.id = t.user_id AND u.disabled_at IS NULL RETURNING t.user_id"
            ),
            {"h": token_hash(body.token)},
        ).scalar_one_or_none()
        if user_id is None:
            raise HTTPException(400, "This link has expired or was already used. Request a new one.")
        name = conn.execute(
            text(
                "UPDATE users SET password_hash = :p, email_verified_at = coalesce(email_verified_at, now()), "
                "display_name = CASE WHEN display_name = '' THEN :n ELSE display_name END, updated_at = now() "
                "WHERE id = :u RETURNING display_name"
            ),
            {"p": hasher.hash(password), "n": body.display_name or "", "u": user_id},
        ).scalar_one()
        if not name:  # raising rolls everything back, so the link still works
            raise HTTPException(422, "Enter your name.")
        params = {"u": user_id}
        conn.execute(
            text("UPDATE account_tokens SET used_at = now() WHERE user_id = :u AND used_at IS NULL"), params
        )
        conn.execute(
            text("UPDATE sessions SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL"), params
        )
        _log(conn, user_id, "password_set", ip)


@router.post("/auth/login", dependencies=[Depends(public)])
def login(body: LoginIn, request: Request, response: Response, db: Db, settings: AppSettings) -> UserOut:
    ip = client_ip(request)
    limit(db, "login-ip", ip or "unknown", times=50, minutes=15)
    limit(db, "login-pair", f"{ip}|{body.email}", times=10, minutes=15)
    limit(db, "login-email", body.email, times=100, minutes=15)
    with db.accounts() as conn:
        user = conn.execute(
            text("SELECT id, email, display_name, password_hash, disabled_at FROM users WHERE email = :e"),
            {"e": body.email},
        ).one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password.get_secret_value()[:128])
    if user is None or not ok or user.disabled_at:
        with db.accounts() as conn:
            _log(conn, user.id if user else None, "login_failed", ip)
        raise HTTPException(401, "The email or password is wrong.")
    token = new_token()
    with db.accounts() as conn:
        # Checked again here, in case the password was changed while we were verifying the old one.
        created = conn.execute(
            text(
                "INSERT INTO sessions (user_id, token_hash, expires_at) "
                "SELECT id, :h, now() + make_interval(days => :d) FROM users "
                "WHERE id = :u AND password_hash = :p AND disabled_at IS NULL FOR SHARE RETURNING id"
            ),
            {"u": user.id, "h": token_hash(token), "d": settings.session_days, "p": user.password_hash},
        ).one_or_none()
        if created is None:
            raise HTTPException(401, "The email or password is wrong.")
        _log(conn, user.id, "login", ip)
    response.set_cookie(
        cookie_name(settings),
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )
    return UserOut(id=user.id, email=user.email, display_name=user.display_name)


@router.post("/auth/logout", status_code=204)
def logout(user: User, response: Response, db: Db, settings: AppSettings) -> None:
    with db.accounts() as conn:
        conn.execute(text("UPDATE sessions SET revoked_at = now() WHERE id = :s"), {"s": user.session_id})
        _log(conn, user.id, "logout", None)
    response.delete_cookie(
        cookie_name(settings), path="/", httponly=True, secure=settings.secure_cookies, samesite="lax"
    )


@router.get("/me")
def me(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, display_name=user.display_name)
