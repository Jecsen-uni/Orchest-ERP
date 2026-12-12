# Company deployment and PostgreSQL recovery

## Deploy a company instance

Copy `.env.company.example` to `.env.company`. Generate a different value for each of the four secrets and keep the file in a directory accessible only to deployment operators.

```bash
python -c "import secrets; print(secrets.token_hex(32))"
docker compose --env-file .env.company -f docker-compose.company.yml up -d --build
docker compose --env-file .env.company -f docker-compose.company.yml exec api python -m app.bootstrap_admin --email admin@example.com --name "Company Administrator"
```

Run the generator four times. The administrator command prompts for a password of at least 16 characters. Sign in with that account and use **Team & Roles → Add user** to provision staff. Share initial passwords through your organization's password manager or other secure channel.

The company Compose project starts with its own PostgreSQL volume and an empty company catalog. A one-shot service applies migrations with the database owner, then grants the API and worker access through the separate `orchest_app` login. That login can append to the inventory ledger and audit tables. Database schema changes and migrations use the owner. PostgreSQL and password-protected Redis stay on the internal network.

The company web service listens on loopback port 8080 by default. Put an HTTPS reverse proxy in front of that port for remote company access. The web service serves API requests on the same origin. Company mode disables public registration, demo seeding, demo logins, and interactive API documentation. Run the original Compose file for the synthetic one-click demo.

### Company access

| Role | Structured financial data and exports | Audit events | Account management |
| --- | --- | --- | --- |
| Administrator | Item costs, order prices and totals, inventory valuation, CSV and PDF | Full audit trail | Create accounts, assign roles, enable or disable access |
| Procurement | Item costs, order prices and totals, inventory valuation, CSV and PDF | An individual stock operation or the receipts for a specific PO | |
| Warehouse | Operational quantities and order details | An individual stock operation or the receipts for a specific PO | |
| Viewer | Read-only operational quantities and order details | | |

CSV includes item costs and purchase order PDFs include price details, so both use the financial access rule. The API enforces these rules even when requests bypass the UI. Disabled accounts lose access at the next API request and cannot refresh their sessions.

## Back up and verify

Run the commands from the repository root with Python 3.12 or later and the company PostgreSQL service running.

```bash
python scripts/postgres_recovery.py drill
python scripts/postgres_recovery.py backup
python scripts/postgres_recovery.py verify backups/orchest-REPLACE_WITH_SUFFIX
```

`drill` performs both steps. `backup` writes `database.dump` and `manifest.json` to a timestamped directory. Keep them together in encrypted backup storage. The archive contains company records and account password hashes.

The archive and per-table fingerprints come from one exported PostgreSQL snapshot. Verification checks the archive checksum, restores it into a newly named database, and compares row counts and row fingerprints for orders and lines, stock balances, inventory movements, operations, audits, accounts, and catalog records. It removes the verification database after the comparison. A restore or data mismatch exits with a nonzero status. Restore archives only from a source you trust. [PostgreSQL snapshot documentation](https://www.postgresql.org/docs/16/functions-admin.html#FUNCTIONS-SNAPSHOT-SYNCHRONIZATION) · [PostgreSQL backup documentation](https://www.postgresql.org/docs/16/app-pgdump.html)

For a company stack started with a custom Compose project or env file, pass the same `--project-name` and `--env-file` before the script subcommand.

## Recover a company instance

Verify the archive first. Start PostgreSQL in a fresh Compose project with its own volume and fresh secrets, using an env file such as `.env.recovery`. Keep the company web, API, and worker stopped while restoring.

The following shell example restores into the fresh project's empty `orchest` database.

```bash
docker compose --env-file .env.recovery -f docker-compose.company.yml -p orchest-restore up -d --wait postgres
restore_container=$(docker compose --env-file .env.recovery -f docker-compose.company.yml -p orchest-restore ps -q postgres)
docker cp backups/orchest-REPLACE_WITH_SUFFIX/database.dump "$restore_container:/tmp/orchest-restore.dump"
docker exec "$restore_container" pg_restore -U orchest_owner -d orchest --single-transaction --no-owner --no-privileges /tmp/orchest-restore.dump
docker exec "$restore_container" rm /tmp/orchest-restore.dump
docker compose --env-file .env.recovery -f docker-compose.company.yml -p orchest-restore up -d --build
```

The startup migration provisions the runtime grants on the restored database. Check the restored warehouse balances and orders before routing users to the new instance. Sign in with restored accounts using the new deployment's signing key.
