from fastapi import APIRouter

from app.api.v1 import (
    audit_logs,
    auth,
    dashboard,
    inventory,
    products,
    purchase_orders,
    sales_orders,
    suppliers,
    warehouses,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(warehouses.router)
api_router.include_router(products.router)
api_router.include_router(suppliers.router)
api_router.include_router(inventory.router)
api_router.include_router(purchase_orders.router)
api_router.include_router(sales_orders.router)
api_router.include_router(audit_logs.router)
