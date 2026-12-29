"""The administrator's routes, under /api/admin.

Who is an administrator is decided by the admin_users table (auth.require_admin), which only
make_admin.py writes; anyone else gets a 404, the
answer a page that does not exist would give. These routes show numbers about accounts and nothing
anyone wrote: this service never holds a message, and it must not start to. Every action writes one
log line with ids only (never an e-mail, a name or a password).
"""

import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth import end_all_sessions, hash_password, is_admin, require_admin
from database import get_db
from models import AccountDeletion, AdminUser, BlockedUser, PasswordReset, User, UserSession
from rate_limit import chat_daily_limiter, login_account_limiter, quality_limiter, too_many
import quality_pdf
import quality_report
import quality_reviews
import quality_runs
import reset_tokens
import security_log
import system_metrics

logger = logging.getLogger(__name__)

MAX_USERS_LISTED = 500

# No look-alike characters (no 0 O 1 l I), so a password read from a screen can be typed
TEMPORARY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def _no_store(response: Response) -> None:
    # The list holds e-mails and the reset holds a password: neither may be kept by a browser or a proxy
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/admin", dependencies=[Depends(_no_store)])


def temporary_password() -> str:
    """Three groups of four, like `kfm3-p8xw-hz2c`, from the operating system's random source."""

    return "-".join("".join(secrets.choice(TEMPORARY_ALPHABET) for _ in range(4)) for _ in range(3))


def _target(db: Session, admin: User, user_id: str, what: str) -> User:
    """The account an action is about. Not yourself, not another administrator, and it must exist."""

    found = db.get(User, user_id)

    if found is None or db.get(AccountDeletion, user_id) is not None:
        raise HTTPException(status_code=404, detail="No such account.")

    if found.id == admin.id:
        raise HTTPException(status_code=400, detail=f"You cannot {what} your own account here.")

    if is_admin(found):
        raise HTTPException(status_code=400, detail="An administrator's account cannot be changed here.")

    return found


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Every account with its numbers: messages today against the limit, open sessions, blocked or not."""

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    there = db.query(User).filter(User.id.not_in(select(AccountDeletion.user_id)))  # not those being deleted
    users = there.order_by(User.email).limit(MAX_USERS_LISTED).all()
    total = there.count()
    admins = {row[0] for row in db.query(AdminUser.user_id).all()}
    blocked = {row[0] for row in db.query(BlockedUser.user_id).all()}
    must_change = {row[0] for row in db.query(PasswordReset.user_id).all()}
    open_sessions = dict(
        db.query(UserSession.user_id, func.count(UserSession.id))
        .filter(UserSession.expires_at > now)
        .group_by(UserSession.user_id)
        .all()
    )

    return {
        "total": total,
        "daily_limit": chat_daily_limiter.max_events,
        "users": [
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "is_admin": user.id in admins,
                "is_blocked": user.id in blocked,
                "must_change_password": user.id in must_change,
                "messages_today": chat_daily_limiter.count(user.id),
                "open_sessions": open_sessions.get(user.id, 0),
            }
            for user in users
        ],
    }


@router.get("/metrics")
async def read_metrics(admin: User = Depends(require_admin)):
    """The numbers of all services together: counts and times only."""

    return {"services": await system_metrics.collect()}


# ---------- Answer quality: test runs with invented questions, never a user's chat ----------

def quality_admin(admin: User = Depends(require_admin)) -> User:
    allowed, retry_after = quality_limiter.allow(admin.id)

    if not allowed:
        raise too_many(retry_after, "requests for the quality page")

    return admin


def _run(run_id: str) -> dict:
    found = quality_runs.one(run_id)

    if found is None:
        raise HTTPException(status_code=404, detail="No such run.")

    return found


@router.get("/quality")
def list_quality_runs(admin: User = Depends(quality_admin), db: Session = Depends(get_db)):
    return {"runs": quality_reviews.summaries(db, admin.id, quality_runs.listed())}


@router.get("/quality/{run_id}")
def read_quality_run(run_id: str, admin: User = Depends(quality_admin), db: Session = Depends(get_db)):
    return quality_reviews.detail(db, admin.id, _run(run_id))


@router.get("/quality/{run_id}/report")
def read_quality_report(run_id: str, admin: User = Depends(quality_admin), db: Session = Depends(get_db)):
    """The whole run with every score, also of answers this administrator has not judged: asked for on purpose."""

    return quality_report.build(db, admin.id, _run(run_id))


@router.get("/quality/{run_id}/report.pdf")
def download_quality_report(run_id: str, admin: User = Depends(quality_admin), db: Session = Depends(get_db)):
    return Response(
        quality_pdf.make(quality_report.build(db, admin.id, _run(run_id))),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="infomate-quality-{run_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.put("/quality/{run_id}/questions/{question_id}/review")
def review_answer(
    run_id: str, question_id: str, review: quality_reviews.Review,
    admin: User = Depends(quality_admin), db: Session = Depends(get_db),
):
    """Save this administrator's judgement; the answer comes back with the AI judge's scores."""

    run = _run(run_id)

    if all(one["id"] != question_id for one in run["questions"]):
        raise HTTPException(status_code=404, detail="No such question.")

    quality_reviews.save(db, admin.id, run_id, question_id, review)

    return next(one for one in quality_reviews.detail(db, admin.id, run)["questions"] if one["id"] == question_id)


@router.post("/users/{user_id}/block")
def block_user(user_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Block an account and end its sessions at once. Blocking twice is the same as once."""

    target = _target(db, admin, user_id, "block")

    if db.get(BlockedUser, target.id) is None:
        db.add(BlockedUser(user_id=target.id))
        db.commit()

    ended = end_all_sessions(db, target.id)
    logger.info("Admin action: admin=%s action=block target=%s sessions_ended=%d", admin.id, target.id, ended)

    return {"user_id": target.id, "is_blocked": True}


@router.post("/users/{user_id}/unblock")
def unblock_user(user_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    target = _target(db, admin, user_id, "unblock")

    db.query(BlockedUser).filter(BlockedUser.user_id == target.id).delete()
    db.commit()
    logger.info("Admin action: admin=%s action=unblock target=%s", admin.id, target.id)

    return {"user_id": target.id, "is_blocked": False}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Give the account a temporary password, shown ONCE in this reply. Its sessions end, and until the
    user has chosen a new password nothing else works for them. Never logged."""

    target = _target(db, admin, user_id, "reset")
    temporary = temporary_password()

    target.password_hash = hash_password(temporary)
    reset_tokens.spend(db, target.id)  # a link someone asked for earlier must not get around the reset

    if db.get(PasswordReset, target.id) is None:
        db.add(PasswordReset(user_id=target.id))

    db.commit()
    end_all_sessions(db, target.id)
    security_log.record(db, target.id, "password_reset_by_admin", "")

    # The usual reason for a reset is a locked-out user: let them try the temporary password at once
    login_account_limiter.reset(target.email.lower())

    logger.info("Admin action: admin=%s action=reset-password target=%s", admin.id, target.id)

    return {"user_id": target.id, "temporary_password": temporary}
