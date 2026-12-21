import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from database import get_db
from rate_limit import (
    client_ip,
    login_account_limiter,
    login_failure_limiter,
    login_ip_limiter,
    password_change_limiter,
    signup_ip_limiter,
    too_many,
)
from models import PasswordReset, User
from passwords import is_common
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

    return found


@router.get("/health")
def health_check():
    return {"status": "healthy"}


@router.post("/signup")
def signup(
    data: SignupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Stops one address from creating accounts in bulk
    allowed, retry_after = signup_ip_limiter.allow(client_ip(request))

    if not allowed:
        raise too_many(retry_after, "sign-ups from your network")

    if is_common(data.password):
        raise HTTPException(
            status_code=400,
            detail="That password is too common. Choose one that is harder to guess."
        )

    email = str(data.email).lower()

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
        username=data.username.strip(),
        email=email,
        password_hash=hash_password(data.password),
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    # Log the new user in: start a session and set the cookie
    set_session_cookie(response, create_session(db, user.id))

    return {
        **user_info(user),
        "message": "Account created successfully.",
    }


@router.post("/login")
def login(
    data: LoginRequest,
    request: Request,
    response: Response,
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
    set_session_cookie(response, create_session(db, user.id))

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
    response: Response,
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

    if is_common(data.new_password):
        raise HTTPException(
            status_code=400,
            detail="That password is too common. Choose one that is harder to guess.",
        )

    if data.new_password == data.current_password:
        raise HTTPException(
            status_code=400,
            detail="Choose a password that is different from your current one.",
        )

    user.password_hash = hash_password(data.new_password)
    db.query(PasswordReset).filter(PasswordReset.user_id == user.id).delete()
    db.commit()

    # Every session ends, this browser's too: it is given a new one, so a cookie that leaked
    # before the change can no longer be used.
    others = max(end_all_sessions(db, user.id) - 1, 0)
    set_session_cookie(response, create_session(db, user.id))
    response.headers["Cache-Control"] = "no-store"

    logger.info("Password changed: user=%s signed_out=%d", user.id, others)

    return {
        "message": "Password changed.",
        "signed_out_other_devices": others,
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_info(user, db)