import argparse
import asyncio
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import async_session_factory
from app.models.user import User, UserRole
from app.schemas.auth import UserCreate
from app.services.accounts import create_account, lock_account_changes


async def bootstrap_admin(payload: UserCreate) -> None:
    async with async_session_factory() as db:
        await lock_account_changes(db)
        if await db.scalar(select(User.id).where(User.role == UserRole.ADMIN).limit(1)):
            raise SystemExit("An administrator already exists. Use Team & Roles to add accounts.")
        try:
            await create_account(
                db, payload, role=UserRole.ADMIN, actor=None, action="ADMIN_BOOTSTRAPPED"
            )
        except HTTPException as error:
            raise SystemExit(error.detail) from None


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first company administrator.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    if not get_settings().is_company:
        parser.error("Administrator bootstrap requires company mode.")
    password = getpass("Administrator password: ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    try:
        payload = UserCreate(email=args.email, full_name=args.name, password=password)
    except ValidationError:
        parser.error(
            "Supply a valid email, a name of 2–120 characters, and a password of 16–128 characters."
        )
    asyncio.run(bootstrap_admin(payload))
    print("Company administrator created.")


if __name__ == "__main__":
    main()
