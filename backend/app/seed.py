import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEMO_ACCOUNT_EMAILS, get_settings
from app.core.database import async_session_factory
from app.core.security import hash_password
from app.models import (
    MovementType,
    POStatus,
    Product,
    ProductReorderDefault,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesOrder,
    SalesOrderItem,
    SOStatus,
    Supplier,
    User,
    UserRole,
    Warehouse,
    WarehouseSkuAssignment,
)
from app.schemas.purchase_order import POReceiveLine, PurchaseOrderReceiveRequest
from app.services.audit import record_audit_log
from app.services.inventory import apply_stock_movement, reserve_stock
from app.services.purchase_order import receive_purchase_order
from app.services.sales_order import ship_sales_order

DEMO_PASSWORD = "DemoUser123!"


async def seed_database(db: AsyncSession) -> None:
    settings = get_settings()
    if settings.is_company:
        raise RuntimeError("Demo seeding is disabled in company mode.")
    if settings.is_public_demo and await db.scalar(
        select(User.id).where(User.email.not_in(DEMO_ACCOUNT_EMAILS)).limit(1)
    ):
        raise RuntimeError("Public demo seeding requires a database reserved for the demo.")
    existing_admin = (
        await db.execute(select(User).where(User.email == "admin@supplychainos.dev"))
    ).scalar_one_or_none()
    if existing_admin is not None:
        return

    users = [
        User(
            email="admin@supplychainos.dev",
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Elena Rostova (Admin)",
            role=UserRole.ADMIN,
        ),
        User(
            email="procurement@supplychainos.dev",
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Marcus Vance (Procurement)",
            role=UserRole.PROCUREMENT,
        ),
        User(
            email="warehouse@supplychainos.dev",
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Devon Park (Warehouse Lead)",
            role=UserRole.WAREHOUSE,
        ),
        User(
            email="viewer@supplychainos.dev",
            password_hash=hash_password(DEMO_PASSWORD),
            full_name="Claire Lin (Finance Viewer)",
            role=UserRole.VIEWER,
        ),
    ]
    db.add_all(users)
    await db.flush()
    admin_user, proc_user, wh_user, _ = users

    warehouses = [
        Warehouse(code="WH-NYC", name="Newark East Hub", location="Newark, NJ"),
        Warehouse(code="WH-LAX", name="Pacific Gateway DC", location="Ontario, CA"),
        Warehouse(code="WH-ORD", name="Midwest Central Depot", location="Chicago, IL"),
    ]
    db.add_all(warehouses)

    products = [
        Product(
            sku="SKU-SRV-100",
            name="Rackmount Server Chassis 2U",
            description="Dual-socket 2U enterprise chassis with redundant PSU",
            category="Compute Hardware",
            unit_cost=Decimal("890.00"),
            reorder_point=15,
            reorder_qty=30,
        ),
        Product(
            sku="SKU-NET-204",
            name="Managed 48-Port SFP+ Switch",
            description="L3 rack switch with 10GbE uplinks",
            category="Networking",
            unit_cost=Decimal("640.00"),
            reorder_point=20,
            reorder_qty=25,
        ),
        Product(
            sku="SKU-SSD-4TB",
            name="Enterprise NVMe U.3 SSD 4TB",
            description="Gen4 PCIe datacenter solid-state drive",
            category="Storage",
            unit_cost=Decimal("315.00"),
            reorder_point=40,
            reorder_qty=80,
        ),
        Product(
            sku="SKU-PDU-012",
            name="Smart Metered 30A Rack PDU",
            description="Zero-U vertical power distribution unit",
            category="Power & Cooling",
            unit_cost=Decimal("245.00"),
            reorder_point=25,
            reorder_qty=40,
        ),
        Product(
            sku="SKU-CAT-6A",
            name="Cat6A Shielded Patch Bundle (50pk)",
            description="3ft LSZH shielded copper patch cords",
            category="Cabling",
            unit_cost=Decimal("110.00"),
            reorder_point=30,
            reorder_qty=60,
        ),
        Product(
            sku="SKU-OPT-10G",
            name="10GBASE-SR SFP+ Transceiver",
            description="Multimode 850nm optical transceiver module",
            category="Networking",
            unit_cost=Decimal("38.50"),
            reorder_point=50,
            reorder_qty=120,
        ),
    ]
    db.add_all(products)

    suppliers = [
        Supplier(
            name="Apex MicroSystems Supply",
            contact_name="Jordan Alvarez",
            contact_email="orders@apexmicro.example.com",
            phone="+1 (555) 234-8890",
            lead_time_days=5,
            payment_terms="NET 30",
        ),
        Supplier(
            name="Pacific Fiber & Optics Co.",
            contact_name="Mei Chen",
            contact_email="sales@pacificfiber.example.com",
            phone="+1 (555) 901-4421",
            lead_time_days=10,
            payment_terms="NET 45",
        ),
        Supplier(
            name="Gridline Power Systems",
            contact_name="Samir Patel",
            contact_email="fulfillment@gridlinepower.example.com",
            phone="+1 (555) 482-1930",
            lead_time_days=7,
            payment_terms="NET 30",
        ),
    ]
    db.add_all(suppliers)
    await db.flush()

    wh_nyc, wh_lax, wh_ord = warehouses
    srv, switch, ssd, pdu, cat6, optic = products
    sup_apex, sup_fiber, sup_grid = suppliers
    db.add(
        ProductReorderDefault(
            product_id=switch.id,
            supplier_id=sup_fiber.id,
            quantity=24,
            unit_cost=Decimal("615.50"),
        )
    )

    # Initial stock distribution across warehouses (intentionally includes a couple low-stock SKUs)
    initial_stock = [
        (wh_nyc, srv, 28, -3),
        (wh_nyc, switch, 12, -4),  # low stock (< 20)
        (wh_nyc, ssd, 65, -2),
        (wh_nyc, pdu, 35, -1),
        (wh_nyc, optic, 140, -1),
        (wh_lax, srv, 10, -2),  # low stock (< 15)
        (wh_lax, ssd, 95, -5),
        (wh_lax, cat6, 52, -3),
        (wh_ord, switch, 34, -2),
        (wh_ord, pdu, 18, -1),  # low stock (< 25)
        (wh_ord, optic, 32, -2),  # low stock (< 50)
    ]
    now = datetime.now(UTC)
    for wh, prod, qty, day_offset in initial_stock:
        db.add(WarehouseSkuAssignment(warehouse_id=wh.id, product_id=prod.id))
        await apply_stock_movement(
            db,
            warehouse_id=wh.id,
            product_id=prod.id,
            delta_qty=qty,
            movement_type=MovementType.ADJUSTMENT,
            reference_type="opening_balance",
            reference_id="SEED-OPENING",
            actor=admin_user,
            notes="Initial seeded warehouse stock",
            created_at=now + timedelta(days=day_offset),
        )

    # Sample Purchase Order 1: Received
    po_received = PurchaseOrder(
        po_number="PO-20261201-A104",
        supplier_id=sup_apex.id,
        warehouse_id=wh_nyc.id,
        status=POStatus.APPROVED,
        expected_date=date.today() - timedelta(days=2),
        notes="Quarterly server & SSD replenishment",
        created_by=proc_user.id,
        approved_by=admin_user.id,
        approved_at=now - timedelta(days=3),
    )
    po_received.items.extend(
        [
            PurchaseOrderItem(product_id=srv.id, ordered_qty=10, unit_cost=srv.unit_cost),
            PurchaseOrderItem(product_id=ssd.id, ordered_qty=25, unit_cost=ssd.unit_cost),
        ]
    )
    db.add(po_received)

    # Sample Purchase Order 2: Approved & Ready for Receiving
    po_approved = PurchaseOrder(
        po_number="PO-20261202-B208",
        supplier_id=sup_fiber.id,
        warehouse_id=wh_nyc.id,
        status=POStatus.APPROVED,
        expected_date=date.today() + timedelta(days=3),
        notes="Urgent replenishment for low-stock switches and optics",
        created_by=proc_user.id,
        approved_by=proc_user.id,
        approved_at=now - timedelta(hours=6),
    )
    po_approved.items.extend(
        [
            PurchaseOrderItem(
                product_id=switch.id, ordered_qty=25, received_qty=0, unit_cost=switch.unit_cost
            ),
            PurchaseOrderItem(
                product_id=optic.id, ordered_qty=100, received_qty=0, unit_cost=optic.unit_cost
            ),
        ]
    )
    db.add(po_approved)

    # Sample Purchase Order 3: Submitted awaiting approval
    po_submitted = PurchaseOrder(
        po_number="PO-20261202-C312",
        supplier_id=sup_grid.id,
        warehouse_id=wh_ord.id,
        status=POStatus.SUBMITTED,
        expected_date=date.today() + timedelta(days=7),
        notes="Midwest PDU restock",
        created_by=proc_user.id,
    )
    po_submitted.items.append(
        PurchaseOrderItem(
            product_id=pdu.id, ordered_qty=40, received_qty=0, unit_cost=pdu.unit_cost
        )
    )
    db.add(po_submitted)
    await db.flush()
    await receive_purchase_order(
        db,
        po_received.id,
        PurchaseOrderReceiveRequest(
            items=[
                POReceiveLine(product_id=srv.id, qty_received=10),
                POReceiveLine(product_id=ssd.id, qty_received=25),
            ],
            notes="Sample order receipt",
        ),
        wh_user,
    )

    # Sample Sales Orders
    so_shipped = SalesOrder(
        so_number="SO-20261201-S901",
        warehouse_id=wh_nyc.id,
        customer_name="Northstar Cloud Corp",
        customer_email="receiving@northstar.example.com",
        status=SOStatus.CONFIRMED,
        notes="Priority rack build shipment",
        created_by=wh_user.id,
    )
    so_shipped.items.extend(
        [
            SalesOrderItem(product_id=srv.id, qty=4, unit_price=Decimal("1199.00")),
            SalesOrderItem(product_id=ssd.id, qty=12, unit_price=Decimal("410.00")),
        ]
    )
    db.add(so_shipped)
    await db.flush()
    await reserve_stock(db, warehouse_id=wh_nyc.id, product_id=srv.id, qty=4)
    await reserve_stock(db, warehouse_id=wh_nyc.id, product_id=ssd.id, qty=12)
    await ship_sales_order(db, so_shipped.id, wh_user)

    so_confirmed = SalesOrder(
        so_number="SO-20261202-S905",
        warehouse_id=wh_lax.id,
        customer_name="Horizon AI Labs",
        customer_email="ops@horizonai.example.com",
        status=SOStatus.CONFIRMED,
        notes="Awaiting carrier pickup",
        created_by=proc_user.id,
    )
    so_confirmed.items.append(
        SalesOrderItem(product_id=ssd.id, qty=10, unit_price=Decimal("415.00"))
    )
    db.add(so_confirmed)
    await db.flush()
    await reserve_stock(db, warehouse_id=wh_lax.id, product_id=ssd.id, qty=10)

    record_audit_log(
        db,
        actor=admin_user,
        action="SYSTEM_SEEDED",
        resource_type="system",
        resource_id="seed-v1",
        changes={"warehouses": 3, "skus": 6, "purchase_orders": 3, "sales_orders": 2},
    )
    await db.commit()


async def main() -> None:
    async with async_session_factory() as db:
        await seed_database(db)


if __name__ == "__main__":
    asyncio.run(main())
