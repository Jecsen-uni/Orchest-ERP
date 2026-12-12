# Orchest ERP

Orchest ERP supports warehouse and procurement workflows. It uses **React (TypeScript)**, **FastAPI (Python)**, **PostgreSQL**, **Redis / ARQ**, and **Docker**.

The ERP uses row locks, order state transitions, a stock movement ledger, role-based access, and an audit trail.

---

## Architecture

```mermaid
flowchart LR
    UI["React 18 + TypeScript SPA<br/>(TanStack Query, TanStack Table, Recharts)"] -->|REST JSON + JWT| API["FastAPI Backend<br/>(Async SQLAlchemy 2.0 + RBAC)"]
    API -->|ACID + SELECT FOR UPDATE| DB[("PostgreSQL 16")]
    API -->|Enqueue Async Jobs| Redis[("Redis")]
    Redis --> Worker["ARQ Worker<br/>(PO Alerts & Low-Stock Scans)"]
```

## Key Engineering Highlights

- **Stock ledger (`inventory_movements`)**. Receipts, shipments, adjustments, and transfers append delta entries with a running `balance_after`. An operation ID links the original result, ledger entries, and audit event. Open **Stock Movements** and follow **Audit event** to inspect the actor and details.
- **PostgreSQL Concurrency Control & Deadlock Prevention**:
  - Atomic balance mutations acquire row-level locks (`SELECT ... FOR UPDATE`) and enforce database check constraints (`qty_on_hand >= 0`, `qty_reserved >= 0`, `qty_reserved <= qty_on_hand`).
  - Inter-warehouse transfers and multi-line sales orders acquire locks in **deterministic UUID order** to eliminate cross-transaction deadlocks.
- **Strict Order State Machines & Automated Replenishment**:
  - **Purchase Orders**. Buyers can edit drafts and return submitted orders to draft. Warehouse staff can receive part or all of an approved order. Buyers can close the unreceived quantity with a reason after a partial receipt. The order keeps ordered, received, and closed quantities visible.
  - **Sales Orders**: `DRAFT -> CONFIRMED` (reserves `qty_reserved` atomically) `-> SHIPPED` (consumes reservation + writes `SO_SHIPMENT` ledger row) or `CANCELLED` (releases reserved stock).
- **Role-Based Access Control (RBAC) & JSON-Diff Audit Trail**:
  - Enforces `admin`, `procurement`, `warehouse`, and `viewer` permissions at API dependency boundaries, complete with an admin **Team & Roles** UI (`UsersPage`) and 1-click demo role logins.
  - Records field-level before/after diffs in `audit_logs` within the same database transaction across catalog edits, order transitions, and stock mutations.

---

## Synthetic demo

```bash
cp .env.example .env
docker compose up --build
```

Services started:
- **Frontend SPA**: http://localhost:5173
- **FastAPI Docs (Swagger)**: http://localhost:8000/docs
- **PostgreSQL 16**: `localhost:5432`
- **Redis 7 + ARQ Worker**: `localhost:6379`

The demo binds these ports to loopback and uses a separate `orchest-demo` Compose project and volume.
The demo runs migrations and seeds the catalog before the API and worker start.

Use the [public demo deployment guide](deploy/public-demo.md) to host a separate synthetic instance over HTTPS.

For company data use the [company deployment and PostgreSQL recovery guide](deploy/README.md).

### Seeded Demo Accounts (Password: `DemoUser123!`)
| Role | Email | Capabilities |
| :--- | :--- | :--- |
| `admin` | `admin@supplychainos.dev` | Full access, Team & RBAC role management, approvals |
| `procurement` | `procurement@supplychainos.dev` | Suppliers, create/submit/approve POs, create/confirm SOs |
| `warehouse` | `warehouse@supplychainos.dev` | Receive POs, stock adjustments/transfers, ship SOs |
| `viewer` | `viewer@supplychainos.dev` | Read-only dashboards, stock ledger, CSV/PDF exports, audit logs |

---

## Local Development & Verification

### Backend
```bash
cd backend
uv venv && uv pip install -e ".[dev]"
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload

# Lint & tests
ruff check app tests
pytest -v
```

### Frontend & E2E
```bash
cd frontend
npm install
npm run dev

# Typecheck, lint, build & Playwright E2E
npm run lint
npm run build
npm run test:e2e
```

### Stock operation retries and reconciliation

The browser saves receipts, adjustments, and transfers in the current tab before submitting them. If a response is lost, reopen the operation in that tab and retry the original submission. API callers can reuse `idempotency_key` with the same payload to recover the original result. Reusing it with changed data returns HTTP 409. Sales orders ship in full, so a repeated shipment request uses the order ID to recover the original result.

Warehouse staff and admins can use **Inventory & Stock Ledger → Check inventory**, or `GET /api/v1/inventory/reconciliation`. The read-only report compares on-hand and reserved stock with the ledger and confirmed sales orders. It also compares purchase and sales order quantities to their movements and checks operation audit events plus legacy manual adjustment audit counts.

In PostgreSQL, the ledger migration blocks updates, deletions, and truncation of movement history. Correct a stock count with a compensating adjustment and identify the original movement or operation in its reason.

### Session recovery

The app keeps the last successful result visible when a refresh fails and offers a retry. Pages and exports share automatic session refresh. If the session expires completely while editing, sign in again in the same tab to resume the open form. The form retains its values and waits for you to submit again.

### Catalog search and sorting

Open a catalog picker in an order or stock form to search by SKU, code, or name and browse matching pages. Sort catalog, order, stock, and audit lists by clicking a sortable header. Sorting applies before pagination. Purchase and sales order lists keep their status filter, sort order, and page in the URL. Open an order number to get a link that opens that order after reload or sign-in.

### Purchase order reorder defaults

Procurement staff and admins can open a SKU in **Products** and select **Reorder defaults** to set its preferred supplier, suggested quantity, and unit cost in USD.

Open **Reorder** on a low-stock alert to start a draft for that SKU and warehouse. Review the suggestion and choose **Use suggested terms** to copy it into the draft. Edit any terms before creating the draft. If the SKU has no active preferred supplier, choose an active supplier and enter its unit cost. You can use the catalog reorder quantity when one is set.

### Receiving on a phone

In **Inventory & Ledger**, search for a SKU and select a warehouse to see its **Available** quantity beside the SKU. Tap the SKU to open its stock history. In **Purchase Orders**, open the order number, enter **Receive now** for each line in the delivery, and tap **Confirm stock receipt**. Leave other lines blank. After a partial receipt, the order shows the new received and remaining quantities.

### Sales order drafts and reservations

Open a draft in **Sales Orders** and choose **Edit draft** to update its lines or fulfillment warehouse. The order shows the currently available stock at that warehouse and the shortage for each line. Choose **Refresh stock** for a new reading. Confirmation checks the available stock again while reserving it. Canceling a confirmed order releases its stock. The warehouse ships confirmed orders in full, including orders with stock already reserved before a SKU was archived.

Purchase order submission and approval require an active supplier, warehouse, and all line SKUs. Approved orders can still be received after a catalog entry is archived, so operators can finish deliveries that were already committed.

### Warehouse SKU assignments

Warehouse staff and admins can open a facility in **Warehouses** and choose **Manage SKU assignments**. Assign each SKU the facility should monitor. Existing warehouse–SKU balances become assignments during the upgrade. Add any new pair you want monitored before its first delivery. Removing an assignment stops monitoring and preserves the stock and order records.

**Reorder Alerts** include assigned, active SKUs at or below their reorder point, including SKUs with no balance yet. **Incoming** shows units still due on approved and partially received purchase orders for that same warehouse and SKU.

### Dashboard purchase order queues

The dashboard shows overdue purchase orders, orders awaiting approval, and incoming receipts. Open an order number to see its details, or choose **View all** to open the filtered purchase order list. Incoming receipts include approved and partially received orders. The overdue queue is the subset with an expected date before the current UTC date. Closing an order detail returns you to its queue.

### Purchase order PDFs and inventory CSVs

Purchase order PDFs embed Noto Sans JP, wrap full SKU and product names, and repeat the item headings on continuation pages. Characters outside the bundled font's coverage appear as visible Unicode code points.

From **Warehouse Balances**, **Export CSV** downloads every balance matching the warehouse, search, and low-stock filters in the current sort order. The file uses UTF-8 and reports costs in USD. **Inventory at current item cost** uses on-hand units multiplied by the SKU's current catalog cost.

### Background purchase order PDFs

Choose **Prepare PDF in background** on an order, then **Download prepared PDF** when its status is ready. Reopen the order to see your most recent export. **Download PDF** still generates a file immediately.

PostgreSQL stores the request, status, and prepared file. Identical request keys from the same user and purchase order return the same job. The ARQ worker picks up pending jobs through Redis and makes up to three attempts, with delays between failed attempts. If Redis or the worker is offline, queued requests can resume once both are running. Company PDF export is limited to admins and procurement staff. Prepared files are available to the account that requested them.

### Dashboard shortcuts

**New Purchase Order** opens a draft from the dashboard for procurement staff and admins. Warehouse staff can use **Receive purchase orders** to open the incoming receipts queue. The dashboard puts purchase queues and stock shortages ahead of the stock movement chart, which loads as you scroll toward it.
