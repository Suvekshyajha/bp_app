import hmac
import os
import unicodedata
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from common.sanitize import strip_hidden_characters
from database import get_db
import devices
import email_checks
import invites
import mailer
import reset_tokens
import security_log
from rate_limit import (
    client_ip,
    forgot_email_limiter,
    forgot_ip_limiter,
    login_account_limiter,
    login_failure_limiter,
    login_ip_limiter,
    password_change_limiter,
    reset_try_limiter,
    signup_ip_limiter,
    signup_try_limiter,
    too_many,
)
from models import PasswordReset, User
from passwords import is_common, is_leaked
from auth import (
    DUMMY_PASSWORD_HASH,
    SESSION_COOKIE_NAME,
    clear_session_cookie,
    create_session,
    delete_session,
    end_all_sessions,
    get_current_user,
    hash_password,
    is_admin,
    is_blocked,
    must_change_password,
    set_session_cookie,
    verify_password,
)
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

# Far longer than any real password; hashing a huge one only wastes memory
MAX_PASSWORD_CHARS = 1024


class SignupRequest(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=MAX_PASSWORD_CHARS)
    invite_code: str = Field(default="", max_length=200)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8, max_length=MAX_PASSWORD_CHARS)


# The same words whether or not the address has an account, so the form cannot be used to find accounts
FORGOT_MESSAGE = "If an account exists for that address, we have sent a link to it. It works once, for a short time."
BAD_LINK = "This link is not valid or has expired. Ask for a new one."


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=MAX_PASSWORD_CHARS)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=MAX_PASSWORD_CHARS)
    new_password: str = Field(min_length=8, max_length=MAX_PASSWORD_CHARS)


def user_info(user: User, db: Session | None = None) -> dict:
    found = {
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "is_admin": is_admin(user),
    }

    if db is not None:
        found["must_change_password"] = must_change_password(db, user.id)
        found["email_unverified"] = email_checks.pending(db, user.id)

    return found


@router.get("/health")
def health_check():
    return {"status": "healthy"}


@router.post("/forgot-password")
def forgot_password(
    data: ForgotPasswordRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Mail a one-time link to choose a new password. The answer is the same for every address."""

    response.headers["Cache-Control"] = "no-store"

    allowed, retry_after = forgot_ip_limiter.allow(client_ip(request))

    if not allowed:
        raise too_many(retry_after, "reset requests from your network")

    email = str(data.email).lower()
    answer = {"message": FORGOT_MESSAGE}

    # Past a few a hour for one address the request is dropped, and the answer still looks the same
    if not forgot_email_limiter.allow(email)[0]:
        logger.warning("Password reset request limited for one address.")
        return answer

    user = db.query(User).filter(User.email == email).first()

    # No mail for an unknown address or for a blocked account (nothing is said about either)
    if user is None or is_blocked(db, user.id):
        return answer

    token = reset_tokens.issue(db, user.id)

    # After the answer is sent, so a slow mail server cannot show whether the account exists
    background.add_task(mailer.send_reset, email, reset_tokens.link(token), reset_tokens.valid_minutes())
    logger.info("Password reset requested: user=%s", user.id)

    return answer


@router.post("/reset-password")
def reset_password(
    data: ResetPasswordRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Choose a new password with the link from the mail. Every session of the account ends, and the
    user logs in again with the new password."""

    response.headers["Cache-Control"] = "no-store"

    allowed, retry_after = reset_try_limiter.allow(client_ip(request))

    if not allowed:
        raise too_many(retry_after, "tries of a reset link from your network")

    user_id = reset_tokens.find(db, data.token)
    user = db.get(User, user_id) if user_id else None

    if user is None or is_blocked(db, user.id):
        raise HTTPException(status_code=400, detail=BAD_LINK)

    # A weak password is refused without spending the link, so another can be chosen
    refuse_weak(data.new_password)

    user.password_hash = hash_password(data.new_password)
    db.query(PasswordReset).filter(PasswordReset.user_id == user.id).delete()  # an administrator's reset is over too
    reset_tokens.spend(db, user.id)
    email_checks.confirm(db, user.id)  # the link came by mail, so the address is theirs
    db.commit()

    ended = end_all_sessions(db, user.id)
    security_log.tell(db, user, "password_reset", devices.of(request), background)

    # Someone who forgot the password has probably tried it a few times: let the new one in at once
    login_account_limiter.reset(user.email.lower())

    logger.info("Password reset by link: user=%s signed_out=%d", user.id, ended)

    return {"message": "Password changed. You can log in with it now."}


def refuse_weak(password: str) -> None:
    """For every place a password is chosen."""

    if is_common(password):
        raise HTTPException(status_code=400, detail="That password is too common. Choose one that is harder to guess.")

    if is_leaked(password):
        raise HTTPException(
            status_code=400,
            detail="That password is known from a data leak of another website. Choose one you use nowhere else.",
        )


def clean_username(raw: str) -> str:
    """The name as it is saved: no hidden characters, single spaces. "" when fewer than 2 characters can be seen."""

    name = " ".join(strip_hidden_characters(raw).split())
    seen = [c for c in name if c != " " and unicodedata.category(c)[0] != "C"]

    return name if len(seen) >= 2 else ""


def signup_code() -> str:
    """The invite code (SIGNUP_CODE). Empty means anyone may sign up."""

    return os.getenv("SIGNUP_CODE", "").strip()


@router.get("/signup-options")
def signup_options():
    """Whether the signup form must ask for an invite code. Never the code itself."""

    return {"invite_required": bool(signup_code()) or invites.required()}


@router.post("/signup")
def signup(
    data: SignupRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    allowed, retry_after = signup_try_limiter.allow(ip)

    if allowed:
        allowed, retry_after = signup_ip_limiter.check(ip)

    if not allowed:
        raise too_many(retry_after, "sign-ups from your network")

    def count_sign_up() -> None:
        """Stops one address from creating accounts in bulk, and from guessing codes or registered emails."""

        allowed, retry_after = signup_ip_limiter.allow(ip)

        if not allowed:
            raise too_many(retry_after, "sign-ups from your network")

    email = str(data.email).lower()
    # Before anything about the address is looked up, so a visitor without the code learns nothing
    code, given, invite_id = signup_code(), data.invite_code.strip(), None

    if (code or invites.required()) and not (code and hmac.compare_digest(given.encode(), code.encode())):
        invite = invites.find(db, given)

        if invite is None or invite.email != email:
            count_sign_up()
            raise HTTPException(status_code=403, detail=(
                "An invite code is needed to sign up." if not given or (invite is None and not invites.required())
                else "This invite is not valid. It may have been used or have expired." if invite is None
                else "This invite is for another email address."
            ))

        invite_id = invite.id

    refuse_weak(data.password)

    username = clean_username(data.username)

    if not username:
        raise HTTPException(status_code=400, detail="Choose a name with at least 2 characters.")

    count_sign_up()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email is already registered."
        )

    user = User(
        id=str(uuid.uuid4()),
        username=username,
        email=email,
        password_hash=hash_password(data.password),
    )

    if invite_id and not invites.spend(db, invite_id):
        db.rollback()
        raise HTTPException(status_code=403, detail="This invite is not valid. It may have been used or have expired.")

    db.add(user)
    confirmation = email_checks.add(db, user.id) if email_checks.enabled() else None

    try:
        db.commit()
    except IntegrityError:
        # Another request registered the address after the check above
        db.rollback()
        raise HTTPException(status_code=409, detail="Email is already registered.") from None

    db.refresh(user)

    if confirmation:
        email_checks.send_link(user.email, confirmation, background)

    # Log the new user in: start a session and set the cookie
    set_session_cookie(response, create_session(db, user.id, devices.of(request)))
    devices.recognise(db, user.id, request, response)  # the browser it is made in is no news

    return {
        **user_info(user, db),
        "message": "Account created successfully.",
    }


@router.post("/login")
def login(
    data: LoginRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    # Stops one address from guessing passwords quickly. Every attempt
    # counts, so trying many accounts from one address is slowed down too.
    allowed, retry_after = login_ip_limiter.allow(client_ip(request))

    if not allowed:
        raise too_many(retry_after, "login attempts")

    email = str(data.email).lower()

    # Counted before the password is checked, so parallel guesses cannot all
    # get in. The address pair first: once it is full, further tries from that
    # address no longer use up the account's own allowance.
    pair = f"{email}|{client_ip(request)}"

    for limiter, key in ((login_failure_limiter, pair), (login_account_limiter, email)):
        allowed, retry_after = limiter.allow(key)

        if not allowed:
            raise too_many(retry_after, "failed login attempts for this account")

    user = db.query(User).filter(
        User.email == email
    ).first()

    correct = verify_password(
        data.password,
        user.password_hash if user else DUMMY_PASSWORD_HASH,
    )

    if not user or not correct:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password."
        )

    login_failure_limiter.reset(pair)
    login_account_limiter.reset(email)

    # Said only to someone who knows the password, so the answer does not show which accounts are blocked
    if is_blocked(db, user.id):
        logger.info("Login refused, account blocked: user=%s", user.id)
        raise HTTPException(status_code=403, detail="This account is blocked.")

    # A new session on every login
    logger.info("Login: user=%s", user.id)
    device = devices.of(request)
    set_session_cookie(response, create_session(db, user.id, device))

    if devices.recognise(db, user.id, request, response):
        security_log.tell(db, user, "new_device", device, background)

    return {
        **user_info(user, db),
        "message": "Login successful.",
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Delete the session on the server, so the cookie stops working everywhere
    delete_session(db, request.cookies.get(SESSION_COOKIE_NAME))
    clear_session_cookie(response)

    return {"message": "Logged out."}


@router.post("/change-password")
def change_password(
    data: ChangePasswordRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change the password of the signed-in user and sign out every other device.

    The current password is asked for, and wrong tries are counted, because anyone holding a
    stolen session could otherwise guess it and take the account over. This browser gets a new
    session; every older one stops working. Neither password is ever logged.
    """

    # Counted before the password is checked, so parallel guesses cannot all get in
    allowed, retry_after = password_change_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "wrong password tries")

    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is not right.")

    password_change_limiter.reset(user.id)

    if data.new_password == data.current_password:
        raise HTTPException(
            status_code=400,
            detail="Choose a password that is different from your current one.",
        )

    refuse_weak(data.new_password)

    user.password_hash = hash_password(data.new_password)
    db.query(PasswordReset).filter(PasswordReset.user_id == user.id).delete()
    reset_tokens.spend(db, user.id)  # a link still in a mailbox must not undo this change
    db.commit()

    # Every session ends, this browser's too: it is given a new one, so a cookie that leaked
    # before the change can no longer be used.
    others = max(end_all_sessions(db, user.id) - 1, 0)
    device = devices.of(request)
    set_session_cookie(response, create_session(db, user.id, device))
    security_log.tell(db, user, "password_changed", device, background)
    response.headers["Cache-Control"] = "no-store"

    logger.info("Password changed: user=%s signed_out=%d", user.id, others)

    return {
        "message": "Password changed.",
        "signed_out_other_devices": others,
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_info(user, db)