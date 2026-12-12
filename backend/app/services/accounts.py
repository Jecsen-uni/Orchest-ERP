from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEMO_ACCOUNT_EMAILS, get_settings
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.auth import RegisterRequest
from app.services.audit import record_audit_log


async def lock_account_changes(db: AsyncSession) -> None:
    """Serialize company provisioning and role changes with first-admin setup."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))


async def create_account(
    db: AsyncSession,
    payload: RegisterRequest,
    *,
    role: UserRole,
    actor: User | None,
    action: str,
) -> User:
    email = payload.email.lower()
    if get_settings().is_company and email in DEMO_ACCOUNT_EMAILS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Demo account is reserved"
        )
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=role,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is already registered"
        ) from exc
    record_audit_log(
        db,
        actor=actor if actor is not None else (user if action == "USER_REGISTERED" else None),
        action=action,
        resource_type="user",
        resource_id=user.id,
        changes={"role": role.value, "email": email},
    )
    await db.commit()
    return user
