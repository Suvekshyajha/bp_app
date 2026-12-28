"""The user's own account: confirming the e-mail address, the signed-in devices and the security history."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import devices
import email_checks
import security_log
from auth import SESSION_COOKIE_NAME, get_current_user
from database import get_db
from models import User
from rate_limit import account_limiter, client_ip, too_many, verify_mail_limiter, verify_try_limiter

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
