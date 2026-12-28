"""The signed-in user's own account: confirming the e-mail address."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import email_checks
import mailer
from auth import get_current_user
from database import get_db
from models import User
from rate_limit import client_ip, too_many, verify_mail_limiter, verify_try_limiter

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

    return {"message": "Your email address is confirmed."}


@router.post("/verify-email/resend")
def resend_verification(
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mail a new link to the account's own address. The earlier link stops working."""

    if not email_checks.pending(db, user.id):
        return {"message": "Your email address is already confirmed."}

    allowed, retry_after = verify_mail_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "confirmation mails")

    email_checks.send_link(db, user, background)

    return {"message": "We have sent a new link. It works once, for 24 hours."}
