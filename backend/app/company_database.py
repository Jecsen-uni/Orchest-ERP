import asyncio
import os
from re import fullmatch

from sqlalchemy import select, text

from app.core.config import DEMO_ACCOUNT_EMAILS, get_settings
from app.core.database import engine
from app.models.user import User


async def provision_runtime_role() -> None:
    settings = get_settings()
    if not settings.is_hosted:
        raise RuntimeError("Database role provisioning requires a hosted deployment mode.")
    password = os.getenv("ORCHEST_APP_DB_PASSWORD", "")
    owner_password = engine.url.password or ""
    if not fullmatch(r"[0-9a-fA-F]{64}", password) or password.lower() == owner_password.lower():
        raise RuntimeError("Set distinct 64-character hex owner and runtime database passwords.")

    async with engine.begin() as conn:
        if settings.is_company:
            demo_account = await conn.scalar(
                select(User.id).where(User.email.in_(DEMO_ACCOUNT_EMAILS)).limit(1)
            )
            if demo_account:
                raise RuntimeError("Company startup refused a database containing demo accounts.")
        exists = await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'orchest_app'"))
        if not exists:
            await conn.execute(text("CREATE ROLE orchest_app"))
        await conn.execute(
            text("SELECT set_config('orchest.runtime_password', :password, true)"),
            {"password": password},
        )
        await conn.execute(
            text("""
            DO $$
            BEGIN
                EXECUTE format(
                    'ALTER ROLE orchest_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                     NOREPLICATION NOBYPASSRLS PASSWORD %L',
                    current_setting('orchest.runtime_password')
                );
            END;
            $$
        """)
        )
        database = await conn.scalar(text("SELECT current_database()"))
        name = conn.dialect.identifier_preparer.quote(database)
        await conn.exec_driver_sql(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC")
        await conn.exec_driver_sql(f"GRANT CONNECT ON DATABASE {name} TO orchest_app")
        await conn.execute(text("REVOKE ALL ON SCHEMA public FROM PUBLIC"))
        await conn.execute(text("GRANT USAGE ON SCHEMA public TO orchest_app"))
        await conn.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO orchest_app"
            )
        )
        await conn.execute(text("REVOKE ALL ON alembic_version FROM orchest_app"))
        await conn.execute(
            text(
                "REVOKE UPDATE, DELETE, TRUNCATE "
                "ON inventory_movements, audit_logs FROM orchest_app"
            )
        )


if __name__ == "__main__":
    asyncio.run(provision_runtime_role())
