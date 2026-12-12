from sqlalchemy import and_, func, select

from app.models.inventory import InventoryBalance
from app.models.product import Product
from app.models.purchase_order import RECEIVABLE_PO_STATUSES, PurchaseOrder, PurchaseOrderItem
from app.models.warehouse import Warehouse
from app.models.warehouse_sku import WarehouseSkuAssignment


def low_stock_assignments():
    on_hand = func.coalesce(InventoryBalance.qty_on_hand, 0)
    reserved = func.coalesce(InventoryBalance.qty_reserved, 0)
    available = on_hand - reserved
    return (
        select(
            Warehouse.id.label("warehouse_id"),
            Warehouse.code.label("warehouse_code"),
            Product.id.label("product_id"),
            Product.sku,
            Product.name.label("product_name"),
            on_hand.label("qty_on_hand"),
            reserved.label("qty_reserved"),
            available.label("qty_available"),
            Product.reorder_point,
            Product.reorder_qty,
        )
        .select_from(WarehouseSkuAssignment)
        .join(Warehouse, Warehouse.id == WarehouseSkuAssignment.warehouse_id)
        .join(Product, Product.id == WarehouseSkuAssignment.product_id)
        .outerjoin(
            InventoryBalance,
            and_(
                InventoryBalance.warehouse_id == Warehouse.id,
                InventoryBalance.product_id == Product.id,
            ),
        )
        .where(
            Warehouse.is_active.is_(True),
            Product.is_active.is_(True),
            available <= Product.reorder_point,
        )
    )


def incoming_po_quantity(assignments):
    remaining = (
        PurchaseOrderItem.ordered_qty
        - PurchaseOrderItem.received_qty
        - PurchaseOrderItem.closed_qty
    )
    return (
        select(func.coalesce(func.sum(remaining), 0))
        .select_from(PurchaseOrderItem)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id)
        .where(
            PurchaseOrder.warehouse_id == assignments.c.warehouse_id,
            PurchaseOrderItem.product_id == assignments.c.product_id,
            PurchaseOrder.status.in_(RECEIVABLE_PO_STATUSES),
        )
        .correlate(assignments)
        .scalar_subquery()
    )
