"""Make an account an administrator, or take that back. Run on the server, in this folder:

    python make_admin.py you@example.com
    python make_admin.py --remove you@example.com

The account must already exist: sign up on the website first, and be sure that account is yours. This
command is the only thing that writes the admin_users table.
"""

import argparse
import sys

import models
from common.database import create_schema
from database import Base, SessionLocal, engine


def create_tables() -> None:
    # The server makes missing tables when it starts; it may not have started since the upgrade
    create_schema(engine, Base.metadata)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Make an account an administrator.")
    parser.add_argument("email", help="the address the account signed up with")
    parser.add_argument("--remove", action="store_true", help="the account stops being an administrator")
    args = parser.parse_args(argv)

    create_tables()

    with SessionLocal() as db:
        user = db.query(models.User).filter(models.User.email == args.email.strip().lower()).first()

        if user is None:
            print("No account has that address. Sign up on the website first.", file=sys.stderr)
            return 1

        row = db.get(models.AdminUser, user.id)

        if args.remove and row is not None:
            db.delete(row)
        elif not args.remove and row is None:
            db.add(models.AdminUser(user_id=user.id))

        db.commit()

        print(f"{user.username} ({user.id}) is {'no longer' if args.remove else 'now'} an administrator.")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
