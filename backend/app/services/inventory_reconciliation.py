from math import ceil

from sqlalchemy import String, case, cast, func, literal, select, true, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.models.audit_log import AuditLog
from app.models.inventory import InventoryBalance, InventoryMovement, MovementType
from app.models.product import Product
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.models.sales_order import SalesOrder, SalesOrderItem, SOStatus
from app.models.stock_operation import StockOperation
from app.models.warehouse import Warehouse
from app.services.pagination import ListSort


def _quantity_differences(check: str, expected: Select, recorded: Select) -> Select:
    """Compare totals across the union of keys, including unmatched ledger entries."""
    expected_rows = expected.subquery()
    recorded_rows = recorded.subquery()
    quantities = union_all(
        select(
            expected_rows.c.warehouse_id,
            expected_rows.c.product_id,
            expected_rows.c.reference,
            expected_rows.c.qty.label("expected"),
            literal(0).label("recorded"),
        ),
        select(
            recorded_rows.c.warehouse_id,
            recorded_rows.c.product_id,
            recorded_rows.c.reference,
            literal(0),
            recorded_rows.c.qty,
        ),
    ).subquery()
    expected_sum = func.sum(quantities.c.expected)
    recorded_sum = func.sum(quantities.c.recorded)
    return (
        select(
            literal(check).label("check"),
            Warehouse.code.label("warehouse_code"),
            Product.sku,
            func.nullif(quantities.c.reference, "").label("reference"),
            expected_sum.label("expected"),
            recorded_sum.label("recorded"),
        )
        .select_from(quantities)
        .join(Warehouse, Warehouse.id == quantities.c.warehouse_id)
        .join(Product, Product.id == quantities.c.product_id)
        .group_by(Warehouse.code, Product.sku, quantities.c.reference)
        .having(expected_sum != recorded_sum)
    )


def _movement_quantities(movement_type: MovementType, reference_type: str, *, outbound=False):
    reference = case(
        (InventoryMovement.reference_type == reference_type, InventoryMovement.reference_id),
        else_="",
    )
    return select(
        InventoryMovement.warehouse_id,
        InventoryMovement.product_id,
        func.coalesce(reference, "").label("reference"),
        (-InventoryMovement.delta_qty if outbound else InventoryMovement.delta_qty).label("qty"),
    ).where(InventoryMovement.movement_type == movement_type)


def _on_hand_differences() -> Select:
    ledger = select(
        InventoryMovement.warehouse_id,
        InventoryMovement.product_id,
        literal("").label("reference"),
        InventoryMovement.delta_qty.label("qty"),
    )
    balance = select(
        InventoryBalance.warehouse_id,
        InventoryBalance.product_id,
        literal("").label("reference"),
        InventoryBalance.qty_on_hand.label("qty"),
    )
    return _quantity_differences("on_hand", ledger, balance)


def _reserved_differences() -> Select:
    reservations = (
        select(
            SalesOrder.warehouse_id,
            SalesOrderItem.product_id,
            literal("").label("reference"),
            SalesOrderItem.qty.label("qty"),
        )
        .join(SalesOrderItem, SalesOrderItem.sales_order_id == SalesOrder.id)
        .where(SalesOrder.status == SOStatus.CONFIRMED)
    )
    balance = select(
        InventoryBalance.warehouse_id,
        InventoryBalance.product_id,
        literal("").label("reference"),
        InventoryBalance.qty_reserved.label("qty"),
    )
    return _quantity_differences("reserved", reservations, balance)


def _receipt_differences() -> Select:
    order = select(
        PurchaseOrder.warehouse_id,
        PurchaseOrderItem.product_id,
        PurchaseOrder.po_number.label("reference"),
        PurchaseOrderItem.received_qty.label("qty"),
    ).join(PurchaseOrderItem, PurchaseOrderItem.purchase_order_id == PurchaseOrder.id)
    return _quantity_differences(
        "po_receipt", order, _movement_quantities(MovementType.PO_RECEIPT, "purchase_order")
    )


def _shipment_differences() -> Select:
    order = (
        select(
            SalesOrder.warehouse_id,
            SalesOrderItem.product_id,
            SalesOrder.so_number.label("reference"),
            SalesOrderItem.qty.label("qty"),
        )
        .join(SalesOrderItem, SalesOrderItem.sales_order_id == SalesOrder.id)
        .where(SalesOrder.status == SOStatus.SHIPPED)
    )
    return _quantity_differences(
        "so_shipment",
        order,
        _movement_quantities(MovementType.SO_SHIPMENT, "sales_order", outbound=True),
    )


def _operation_audit_differences() -> Select:
    action = case(
        {
            "adjustment": "STOCK_ADJUSTED",
            "transfer": "STOCK_TRANSFERRED",
            "po_receipt": "PO_ITEMS_RECEIVED",
            "so_shipment": "SO_SHIPPED",
        },
        value=StockOperation.kind,
    )
    movement_exists = select(InventoryMovement.id).where(
        InventoryMovement.operation_id == StockOperation.id
    )
    matching_event = (
        select(AuditLog.id)
        .where(
            AuditLog.operation_id == StockOperation.id,
            AuditLog.action == action,
            AuditLog.actor_id == StockOperation.actor_id,
        )
        .exists()
    )
    wrong_actor = movement_exists.where(
        InventoryMovement.created_by != StockOperation.actor_id
    ).exists()
    return select(
        literal("operation_audit").label("check"),
        literal(None, String).label("warehouse_code"),
        literal(None, String).label("sku"),
        cast(StockOperation.id, String).label("reference"),
        literal(1).label("expected"),
        literal(0).label("recorded"),
    ).where(movement_exists.exists(), ~matching_event | wrong_actor)


def _legacy_adjustment_audit_differences(*, sqlite: bool) -> Select:
    movement_id = cast(InventoryMovement.id, String)
    if sqlite:
        # The SQLite test database stores UUIDs without the dashes used in audit resource IDs.
        movement_id = func.printf(
            "%s-%s-%s-%s-%s",
            func.substr(movement_id, 1, 8),
            func.substr(movement_id, 9, 4),
            func.substr(movement_id, 13, 4),
            func.substr(movement_id, 17, 4),
            func.substr(movement_id, 21, 12),
        )
    audit_count = func.count(AuditLog.id)
    return (
        select(
            literal("adjustment_audit").label("check"),
            Warehouse.code.label("warehouse_code"),
            Product.sku,
            movement_id.label("reference"),
            literal(1).label("expected"),
            audit_count.label("recorded"),
        )
        .select_from(InventoryMovement)
        .join(Warehouse, Warehouse.id == InventoryMovement.warehouse_id)
        .join(Product, Product.id == InventoryMovement.product_id)
        .outerjoin(
            AuditLog,
            (AuditLog.resource_id == movement_id)
            & (AuditLog.resource_type == "inventory")
            & (AuditLog.action == "STOCK_ADJUSTED"),
        )
        .where(
            InventoryMovement.movement_type == MovementType.ADJUSTMENT,
            InventoryMovement.reference_type == "manual_adjustment",
            InventoryMovement.operation_id.is_(None),
        )
        .group_by(InventoryMovement.id, Warehouse.code, Product.sku)
        .having(audit_count != 1)
    )


async def reconcile_inventory(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    ordering: ListSort,
) -> dict:
    differences = union_all(
        _on_hand_differences(),
        _reserved_differences(),
        _receipt_differences(),
        _shipment_differences(),
        _operation_audit_differences(),
        _legacy_adjustment_audit_differences(sqlite=db.get_bind().dialect.name == "sqlite"),
    ).cte("differences")
    fields = ("check", "warehouse_code", "sku", "reference", "expected", "recorded")

    def sort_columns(table):
        return ordering.order_by(
            {name: table.c[name] for name in fields},
            default=(),
            tie_breakers=tuple(table.c[name].asc().nulls_last() for name in fields[:4]),
        )

    total = select(func.count().label("total")).select_from(differences).cte("report_count")
    paged = (
        select(differences)
        .order_by(*sort_columns(differences))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .cte("report_page")
    )
    # Read the count and page in one statement, using the same database snapshot.
    stmt = (
        select(total.c.total, *paged.c)
        .select_from(total.outerjoin(paged, true()))
        .order_by(*sort_columns(paged))
    )
    rows = (await db.execute(stmt)).mappings().all()
    count = rows[0]["total"]
    return {
        "items": [dict(row) for row in rows if row["check"] is not None],
        "total": count,
        "page": page,
        "page_size": page_size,
        "pages": max(1, ceil(count / page_size)),
    }
