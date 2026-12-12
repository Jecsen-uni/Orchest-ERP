from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum
from sqlalchemy.ext.asyncio import AsyncAttrs, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import get_settings


def pg_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Bind StrEnum values (not member names) to SQLAlchemy/PostgreSQL Enum columns."""
    return Enum(
        enum_cls,
        name=name,
        values_callable=lambda obj: [e.value for e in obj],
    )


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(AsyncAttrs, DeclarativeBase):
    """Base declarative class for all ORM models."""


class TimestampMixin:
    """Reusable created_at and updated_at UTC timestamp columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


settings = get_settings()

_engine_kwargs: dict = {"echo": False, "future": True, "hide_parameters": True}
if settings.DATABASE_URL.startswith("postgresql"):
    _engine_kwargs.update({"pool_pre_ping": True, "pool_size": 10, "max_overflow": 20})

engine = create_async_engine(settings.DATABASE_URL, **_engine_kwargs)
async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
)
