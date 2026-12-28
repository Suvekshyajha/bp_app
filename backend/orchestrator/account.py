"""The user's own account: confirming the e-mail address, the signed-in devices and the security history."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import account_delete
import account_export
import mailer
import devices
import email_checks
import security_log
from auth import SESSION_COOKIE_NAME, clear_session_cookie, get_current_user, verify_password
from database import get_db
from models import AdminUser, QualityReview, User
from rate_limit import (
    account_limiter, client_ip, export_limiter, password_change_limiter, too_many, verify_mail_limiter, verify_try_limiter,
)

logger = logging.getLogger(__name__)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(dependencies=[Depends(_no_store)])

BAD_LINK = "This link is not valid or has expired. Log in and ask for a new one."


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)


# A POST behind a button: a mail scanner that opens every link cannot spend it
@router.post("/verify-email")
def verify_email(data: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    """Confirm an address with the link from the mail. No login is needed: the link may be opened on a phone."""

    allowed, retry_after = verify_try_limiter.allow(client_ip(request))

    if not allowed:
        raise too_many(retry_after, "tries of a confirmation link from your network")

    user_id = email_checks.verify(db, data.token)

    if user_id is None:
        raise HTTPException(status_code=400, detail=BAD_LINK)

    logger.info("Email address confirmed: user=%s", user_id)
    security_log.record(db, user_id, "email_confirmed", devices.of(request))

    return {"message": "Your email address is confirmed."}


@router.post("/verify-email/resend")
def resend_verification(
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mail a new link to the account's own address. The earlier link stops working."""

    confirmed = {"message": "Your email address is already confirmed."}

    if not email_checks.pending(db, user.id):
        return confirmed

    allowed, retry_after = verify_mail_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "confirmation mails")

    token = email_checks.renew(db, user.id)

    if token is None:
        return confirmed

    email_checks.send_link(user.email, token, background)

    return {"message": "We have sent a new link. It works once, for 24 hours."}


# ---------- Devices and security history ----------

def account_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = account_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "account requests")

    return user


@router.get("/account/devices")
def list_devices(request: Request, user: User = Depends(account_user), db: Session = Depends(get_db)):
    return {"devices": devices.listed(db, user.id, request.cookies.get(SESSION_COOKIE_NAME))}


@router.post("/account/devices/end-others")
def end_other_devices(request: Request, user: User = Depends(account_user), db: Session = Depends(get_db)):
    """Log out every other browser. An open chat there closes at its next heartbeat."""

    ended = devices.end_others(db, user.id, request.cookies.get(SESSION_COOKIE_NAME))

    if ended:
        security_log.record(db, user.id, "others_signed_out", devices.of(request))

    logger.info("Other devices logged out: user=%s ended=%d", user.id, ended)

    return {"ended": ended}


@router.delete("/account/devices/{device_id}", status_code=204)
def end_device(device_id: str, user: User = Depends(account_user), db: Session = Depends(get_db)):
    name = devices.end(db, user.id, device_id)

    if name is None:
        raise HTTPException(status_code=404, detail="That device is not signed in any more.")

    security_log.record(db, user.id, "device_signed_out", name)
    logger.info("Device logged out: user=%s", user.id)


@router.get("/account/security-events")
def security_events(user: User = Depends(account_user), db: Session = Depends(get_db)):
    return {"events": security_log.listed(db, user.id)}


# ---------- Download my data ----------

class PasswordRequest(BaseModel):
    password: str = Field(max_length=1000)


def _check_password(password: str, user: User) -> None:
    """The user has just typed their password: an open browser alone is not enough. Tries are counted together
    with those of a password change, before the check, so there is one budget to guess with."""

    allowed, retry_after = password_change_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "wrong password tries")

    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your password is not right.")

    password_change_limiter.reset(user.id)


def password_checked(data: PasswordRequest, user: User = Depends(get_current_user)) -> User:
    _check_password(data.password, user)
    return user


def _about(request: Request, db: Session, user: User) -> dict:
    """What this service itself keeps about the user, without anything that is a secret."""

    admin = db.query(AdminUser).filter(AdminUser.user_id == user.id).first()
    reviews = db.query(QualityReview).filter(QualityReview.admin_id == user.id).all()

    return {
        "name": user.username,
        "email": user.email,
        "email_confirmed": not email_checks.pending(db, user.id),
        "administrator_since": admin.granted_at.isoformat() if admin and admin.granted_at else None,
        "devices": devices.listed(db, user.id, request.cookies.get(SESSION_COOKIE_NAME)),
        "security_events": security_log.listed(db, user.id),
        "answers_judged": [
            {"run": row.run_id, "question": row.question_id, "correct": row.correct, "grounded": row.grounded,
             "relevant": row.relevant, "found": row.found, "at": row.at.isoformat()}
            for row in reviews
        ],
    }


@router.post("/account/export")
async def export_data(
    request: Request, background: BackgroundTasks, user: User = Depends(password_checked), db: Session = Depends(get_db),
):
    """Everything the user has in InfoMate, as one ZIP (see account_export.py)."""

    # Before the first byte: after it, a failure can only be told inside the file
    try:
        await account_export.check_services(user.id)
    except Exception as error:
        logger.warning("Data download: a service is not reachable (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="Your data cannot be read just now. Please try again in a few minutes.") from None

    allowed, retry_after = await asyncio.to_thread(export_limiter.allow, user.id)

    if not allowed:
        raise HTTPException(
            status_code=429, headers={"Retry-After": str(max(1, int(retry_after)))},
            detail="You have already downloaded your data today. Please try again tomorrow.",
        )

    account = await asyncio.to_thread(_about, request, db, user)
    await asyncio.to_thread(security_log.tell, db, user, "data_downloaded", devices.of(request), background)

    return StreamingResponse(
        account_export.stream(user.id, account),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="infomate-data-{datetime.now(timezone.utc):%Y-%m-%d}.zip"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
        background=background,
    )


# ---------- Delete my account ----------

class DeleteAccountRequest(PasswordRequest):
    confirm: Literal["DELETE"]  # typed by the user


@router.post("/account/delete", status_code=202)
async def delete_account(
    data: DeleteAccountRequest, response: Response, background: BackgroundTasks,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Delete the account and everything in it, for good (see account_delete.py). It is closed when this answers;
    the other services finish in the background."""

    await asyncio.to_thread(_check_password, data.password, user)

    user_id, address = user.id, user.email  # the row is about to lose both
    confirmed = not await asyncio.to_thread(email_checks.pending, db, user_id)

    try:
        await asyncio.to_thread(account_delete.begin, db, user)
    except account_delete.OnlyAdministrator:
        raise HTTPException(
            status_code=409,
            detail="You are the only administrator. Make another account an administrator before you delete this one.",
        ) from None

    account_delete.stop_running(user_id)
    clear_session_cookie(response)

    if confirmed:
        background.add_task(mailer.send_deleted, address, f"{datetime.now(timezone.utc):%d %B %Y, %H:%M} UTC")

    return {"message": "Your account is deleted."}
