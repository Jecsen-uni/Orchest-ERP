"""Back up and verify the PostgreSQL database managed by company Compose."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
OWNER = "orchest_owner"
DATABASE = "orchest"
ARCHIVE = "database.dump"
MANIFEST = "manifest.json"
TABLES_V1 = {
    "alembic_version": "version_num",
    "users": "id",
    "warehouses": "id",
    "suppliers": "id",
    "products": "id",
    "purchase_orders": "id",
    "purchase_order_items": "id",
    "sales_orders": "id",
    "sales_order_items": "id",
    "inventory_balances": "id",
    "inventory_movements": "id",
    "stock_operations": "id",
    "audit_logs": "id",
}
TABLES_V2 = {**TABLES_V1, "product_reorder_defaults": "product_id"}
TABLES_V3 = {**TABLES_V2, "warehouse_sku_assignments": ("warehouse_id", "product_id")}
MANIFEST_TABLES = {
    1: TABLES_V1,
    2: TABLES_V2,
    3: TABLES_V3,
    4: {**TABLES_V3, "purchase_order_pdf_jobs": "id"},
}
END_TABLE = b"ORCHEST_TABLE_DONE"


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Postgres:
    def __init__(self, env_file: Path, project_name: str | None):
        self.command = [
            "docker",
            "compose",
            "--env-file",
            str(env_file.resolve()),
            "-f",
            str(ROOT / "docker-compose.company.yml"),
        ]
        if project_name:
            self.command += ["-p", project_name]
        self.command += ["exec", "-T", "-e", "PGCLIENTENCODING=UTF8", "postgres"]

    def run(self, *arguments: str, **kwargs) -> None:
        subprocess.run([*self.command, *arguments], check=True, **kwargs)

    @contextmanager
    def snapshot(self, database: str):
        command = [
            *self.command,
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            OWNER,
            "-d",
            database,
        ]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as session:
            send(
                session,
                "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET TIME ZONE 'UTC';",
            )
            yield session
            send(session, "ROLLBACK;")
            session.stdin.close()
            if session.wait():
                raise RuntimeError("Snapshot session failed")


def send(session: subprocess.Popen, sql: str) -> None:
    session.stdin.write((sql + "\n").encode("utf-8"))
    session.stdin.flush()


def manifest_tables(
    session: subprocess.Popen, tables: dict[str, str | tuple[str, ...]]
) -> dict:
    result = {}
    for table, key in tables.items():
        keys = (key,) if isinstance(key, str) else key
        order_by = ", ".join(f"t.{column}" for column in keys)
        send(
            session,
            f"COPY (SELECT row_to_json(t)::text FROM public.{table} AS t "
            f"ORDER BY {order_by}) TO STDOUT;",
        )
        send(session, r"\echo ORCHEST_TABLE_DONE")
        content = hashlib.sha256()
        count = 0
        while (line := session.stdout.readline()) and line.rstrip(b"\r\n") != END_TABLE:
            content.update(line)
            count += 1
        if not line:
            raise RuntimeError(f"Could not fingerprint {table}")
        result[table] = {"rows": count, "sha256": content.hexdigest()}
    return result


def backup(postgres: Postgres, output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = output.resolve() / f"orchest-{stamp}-{uuid4().hex[:8]}"
    folder.mkdir(mode=0o700)
    partial = folder / (ARCHIVE + ".part")
    archive = folder / ARCHIVE
    manifest = folder / MANIFEST
    try:
        with postgres.snapshot(DATABASE) as session:
            send(session, "SELECT pg_export_snapshot();")
            snapshot_id = session.stdout.readline().decode("ascii").strip()
            if not re.fullmatch(r"[0-9A-Fa-f-]+", snapshot_id):
                raise RuntimeError("Could not export the backup snapshot")
            send(
                session,
                """
                SELECT CASE
                    WHEN to_regclass('public.purchase_order_pdf_jobs') IS NOT NULL THEN 4
                    WHEN to_regclass('public.warehouse_sku_assignments') IS NOT NULL THEN 3
                    WHEN to_regclass('public.product_reorder_defaults') IS NOT NULL THEN 2
                    ELSE 1
                END;
            """,
            )
            schema = session.stdout.readline().strip()
            if not schema.isdigit() or int(schema) not in MANIFEST_TABLES:
                raise RuntimeError("Could not identify the backup schema")
            version = int(schema)
            with partial.open("xb") as stream:
                postgres.run(
                    "pg_dump",
                    "-U",
                    OWNER,
                    "-d",
                    DATABASE,
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    f"--snapshot={snapshot_id}",
                    stdout=stream,
                )
            tables = manifest_tables(session, MANIFEST_TABLES[version])
        partial.rename(archive)
        manifest.write_text(
            json.dumps(
                {
                    "version": version,
                    "created_at_utc": datetime.now(UTC).isoformat(),
                    "archive_sha256": digest(archive),
                    "tables": tables,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except BaseException:
        for path in (partial, archive, manifest):
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    print(f"Backup written to {folder}")
    return folder


def verify(postgres: Postgres, folder: Path) -> None:
    metadata = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    archive = folder / ARCHIVE
    version = metadata.get("version") if isinstance(metadata, dict) else None
    tables = MANIFEST_TABLES.get(version) if isinstance(version, int) else None
    if (
        tables is None
        or not isinstance(metadata.get("tables"), dict)
        or metadata["tables"].keys() != tables.keys()
    ):
        raise ValueError("Unrecognized backup manifest")
    if digest(archive) != metadata.get("archive_sha256"):
        raise ValueError("Archive checksum does not match its manifest")

    database = f"orchest_restore_{uuid4().hex}"
    started = monotonic()
    postgres.run("createdb", "-U", OWNER, "--template=template0", database)
    try:
        with archive.open("rb") as stream:
            postgres.run(
                "pg_restore",
                "-U",
                OWNER,
                "-d",
                database,
                "--single-transaction",
                "--no-owner",
                "--no-privileges",
                stdin=stream,
            )
        with postgres.snapshot(database) as session:
            actual = manifest_tables(session, tables)
        differences = [
            table for table in tables if actual[table] != metadata["tables"][table]
        ]
        if differences:
            raise ValueError("Restored rows differ for: " + ", ".join(differences))
    finally:
        postgres.run("dropdb", "-U", OWNER, database)

    print(f"Restore verified {len(tables)} tables in {monotonic() - started:.2f}s")
    for table, result in actual.items():
        print(f"  {table}: {result['rows']} rows")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.company")
    parser.add_argument("--project-name")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "drill"):
        commands.add_parser(name).add_argument(
            "--output", type=Path, default=ROOT / "backups"
        )
    commands.add_parser("verify").add_argument("backup_directory", type=Path)
    args = parser.parse_args()
    postgres = Postgres(args.env_file, args.project_name)

    try:
        if args.command == "verify":
            verify(postgres, args.backup_directory)
        else:
            folder = backup(postgres, args.output)
            if args.command == "drill":
                verify(postgres, folder)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Backup or restore verification failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
