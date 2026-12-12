import uuid
from collections.abc import AsyncGenerator, Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEMO_ACCOUNT_EMAILS, get_settings
from app.core.database import async_session_factory
from app.core.security import decode_token
from app.models.user import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(credentials.credentials)
        if payload.get("type") != "access":
            raise ValueError("Invalid token type")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not can_sign_in(user):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


FINANCIAL_ROLES = (UserRole.ADMIN, UserRole.PROCUREMENT)
STOCK_HISTORY_ROLES = (*FINANCIAL_ROLES, UserRole.WAREHOUSE)


def can_sign_in(user: User) -> bool:
    return user.is_active and (
        not get_settings().is_company or user.email.lower() not in DEMO_ACCOUNT_EMAILS
    )


def can_view_financials(user: User) -> bool:
    return not get_settings().is_company or user.role in FINANCIAL_ROLES


def require_roles(
    *allowed_roles: UserRole, company_roles: tuple[UserRole, ...] | None = None
) -> Callable[[User], User]:
    """FastAPI dependency enforcing RBAC on route handlers."""

    async def role_guard(current_user: User = Depends(get_current_user)) -> User:
        roles = (
            company_roles
            if company_roles is not None and get_settings().is_company
            else allowed_roles
        )
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(r.value for r in roles)}",
            )
        return current_user

    return role_guard
