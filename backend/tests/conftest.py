import os
from collections.abc import AsyncGenerator

import httpx
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import Base
from app.core.deps import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.product import Product
from app.models.supplier import Supplier
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse


@pytest_asyncio.fixture
async def db_engine(tmp_path):
    env_url = os.getenv("TEST_DATABASE_URL")
    db_url = env_url or f"sqlite+aiosqlite:///{tmp_path / 'test_erp.db'}"
    is_sqlite = db_url.startswith("sqlite")

    kwargs = (
        {"connect_args": {"check_same_thread": False, "timeout": 15}, "poolclass": NullPool}
        if is_sqlite
        else {"pool_pre_ping": True}
    )
    engine = create_async_engine(db_url, **kwargs)

    if is_sqlite:

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(db_engine):
    return async_sessionmaker(
        db_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(session_factory) -> AsyncGenerator[httpx.AsyncClient, None]:
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver/api/v1") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def users(db_session: AsyncSession) -> dict[str, dict]:
    role_map = {
        "admin": UserRole.ADMIN,
        "procurement": UserRole.PROCUREMENT,
        "warehouse": UserRole.WAREHOUSE,
        "viewer": UserRole.VIEWER,
    }
    created: dict[str, dict] = {}
    for key, role in role_map.items():
        user = User(
            email=f"{key}@test.dev",
            password_hash=hash_password("TestPass123!"),
            full_name=f"Test {key.title()}",
            role=role,
        )
        db_session.add(user)
        await db_session.flush()
        token = create_access_token(user.id, role.value)
        created[key] = {
            "user": user,
            "headers": {"Authorization": f"Bearer {token}"},
        }
    await db_session.commit()
    return created


@pytest_asyncio.fixture
async def catalog(db_session: AsyncSession) -> dict:
    from decimal import Decimal

    wh1 = Warehouse(code="WH-EAST", name="East Hub", location="Newark, NJ")
    wh2 = Warehouse(code="WH-WEST", name="West Hub", location="Oakland, CA")
    prod = Product(
        sku="SKU-TEST-01",
        name="Enterprise Switch",
        category="Networking",
        unit_cost=Decimal("500.00"),
        reorder_point=10,
        reorder_qty=25,
    )
    sup = Supplier(
        name="Test Optics Inc.",
        contact_name="Alex Kim",
        contact_email="alex@testoptics.dev",
        lead_time_days=4,
        payment_terms="NET 30",
    )
    db_session.add_all([wh1, wh2, prod, sup])
    await db_session.commit()
    return {"wh1": wh1, "wh2": wh2, "product": prod, "supplier": sup}
