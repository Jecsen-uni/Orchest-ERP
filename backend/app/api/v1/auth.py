import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import can_sign_in, get_current_user, get_db, require_roles
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserCreate,
    UserResponse,
    UserRoleUpdate,
)
from app.services.accounts import create_account, lock_account_changes
from app.services.audit import record_audit_log
from app.services.crud import get_or_404

router = APIRouter(prefix="/auth", tags=["Auth & Users"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> User:
    if get_settings().is_hosted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return await create_account(
        db, payload, role=UserRole.VIEWER, actor=None, action="USER_REGISTERED"
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )
    if not can_sign_in(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive"
        )

    return TokenResponse(
        access_token=create_access_token(user.id, user.role.value),
        refresh_token=create_refresh_token(user.id),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    payload: RefreshRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    try:
        claims = decode_token(payload.refresh_token)
        if claims.get("type") != "refresh":
            raise ValueError("Invalid token type")
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token"
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not can_sign_in(user):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive"
        )

    return TokenResponse(
        access_token=create_access_token(user.id, user.role.value),
        refresh_token=create_refresh_token(user.id),
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[User]:
    _require_team_management()
    result = await db.execute(select(User).order_by(User.created_at.desc()))
    return list(result.scalars().all())


def _require_team_management() -> None:
    if get_settings().is_public_demo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


async def _lock_admin_change(db: AsyncSession, actor: User) -> None:
    _require_team_management()
    if get_settings().is_company:
        await lock_account_changes(db)
        await db.refresh(actor)
        if not can_sign_in(actor) or actor.role != UserRole.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Admin access is required"
            )


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def add_user(
    payload: UserCreate,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    await _lock_admin_change(db, admin_user)
    return await create_account(
        db, payload, role=payload.role, actor=admin_user, action="USER_CREATED"
    )


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user_role(
    user_id: uuid.UUID,
    payload: UserRoleUpdate,
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    await _lock_admin_change(db, admin_user)
    target = await get_or_404(db, User, user_id, "User")
    if (
        get_settings().is_company
        and target.id == admin_user.id
        and (payload.role != UserRole.ADMIN or payload.is_active is False)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Administrators cannot remove their own admin access",
        )
    changes: dict[str, dict[str, str | bool]] = {}
    if target.role != payload.role:
        changes["role"] = {"before": target.role.value, "after": payload.role.value}
        target.role = payload.role
    if payload.is_active is not None and target.is_active != payload.is_active:
        changes["is_active"] = {"before": target.is_active, "after": payload.is_active}
        target.is_active = payload.is_active

    if changes:
        record_audit_log(
            db,
            actor=admin_user,
            action="USER_UPDATED",
            resource_type="user",
            resource_id=target.id,
            changes=changes,
        )
        await db.commit()
        await db.refresh(target)
    return target
