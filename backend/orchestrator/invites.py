"""Personal invites: an administrator names an e-mail address, and the link made for it opens one account.

The secret is made and kept as in reset_tokens.py: 256 random bits, after a `#` that a browser sends to no server,
and only its hash is in the database. It works once, for that address, for DAYS. The row goes when the account is made.
With SIGNUP_INVITE_ONLY=true nobody can sign up without one (or without SIGNUP_CODE, when that is set as well).
"""

import logging
import os
import secrets
import uuid
from datetime import timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import reset_tokens
from auth import _now, require_admin
from database import get_db
from models import Invite, User

logger = logging.getLogger(__name__)

DAYS = 7
MAX_WAITING = 200


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"  # the answers hold addresses, and one of them the link


router = APIRouter(prefix="/admin/invites", dependencies=[Depends(_no_store)])


def required() -> bool:
    return os.getenv("SIGNUP_INVITE_ONLY", "false").strip().lower() == "true"


def find(db: Session, token: str) -> Invite | None:
    """The invite with this secret, if it can still be used."""

    row = db.query(Invite).filter(Invite.token_hash == reset_tokens.hash_token(token)).first() if token else None

    return row if row is not None and row.expires_at >= _now() else None


def spend(db: Session, invite_id: str) -> bool:
    """Use an invite up. False if it was used or cancelled meanwhile. The caller commits it with the account."""

    return db.query(Invite).filter(Invite.id == invite_id).delete(synchronize_session=False) == 1


class InviteBody(BaseModel):
    email: EmailStr


def _shown(row: Invite) -> dict:
    return {"id": row.id, "email": row.email, "expires_at": row.expires_at.isoformat() + "Z"}


@router.get("")
def list_invites(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """The invites nobody has used yet, newest first. Never a link: it is shown once, when it is made."""

    rows = db.query(Invite).filter(Invite.expires_at >= _now()).order_by(Invite.expires_at.desc()).limit(MAX_WAITING)

    return {"invites": [_shown(row) for row in rows]}


@router.post("", status_code=201)
def create_invite(body: InviteBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """A new link for this address. An earlier one for it stops working."""

    email = str(body.email).lower()

    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="This address already has an account.")

    db.query(Invite).filter((Invite.email == email) | (Invite.expires_at < _now())).delete(synchronize_session=False)

    if db.query(Invite.id).count() >= MAX_WAITING:
        db.rollback()
        raise HTTPException(status_code=409, detail="Too many invites are waiting. Cancel some first.")

    token = secrets.token_urlsafe(32)
    row = Invite(
        id=str(uuid.uuid4()), email=email, token_hash=reset_tokens.hash_token(token), admin_id=admin.id,
        expires_at=_now() + timedelta(days=DAYS),
    )
    db.add(row)

    try:
        db.commit()
    except IntegrityError:  # the same address, invited twice at the same moment
        db.rollback()
        raise HTTPException(status_code=409, detail="This address was invited a moment ago.") from None

    logger.info("Admin action: admin=%s action=invite invite=%s", admin.id, row.id)

    return {**_shown(row), "link": f"{reset_tokens.app_url()}/signup#invite={token}&email={quote(email, safe='@')}"}


@router.delete("/{invite_id}", status_code=204)
def cancel_invite(invite_id: uuid.UUID, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    gone = spend(db, str(invite_id))
    db.commit()

    if not gone:
        raise HTTPException(status_code=404, detail="This invite was used or cancelled.")

    logger.info("Admin action: admin=%s action=cancel-invite invite=%s", admin.id, invite_id)
