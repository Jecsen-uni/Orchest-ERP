export type UserRole = 'admin' | 'procurement' | 'warehouse' | 'viewer'

export type POStatus =
  | 'DRAFT'
  | 'SUBMITTED'
  | 'APPROVED'
  | 'PARTIALLY_RECEIVED'
  | 'RECEIVED'
  | 'CLOSED'
  | 'CANCELLED'

export type SOStatus = 'DRAFT' | 'CONFIRMED' | 'SHIPPED' | 'CANCELLED'

export type MovementType =
  | 'PO_RECEIPT'
  | 'SO_SHIPMENT'
  | 'ADJUSTMENT'
  | 'TRANSFER_IN'
  | 'TRANSFER_OUT'

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface User {
  id: string
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface Warehouse {
  id: string
  code: string
  name: string
  location: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Product {
  id: string
  sku: string
  name: string
  description: string | null
  category: string
  unit_cost: string | null
  reorder_point: number
  reorder_qty: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Supplier {
  id: string
  name: string
  contact_name: string
  contact_email: string
  phone: string | null
  lead_time_days: number
  payment_terms: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface InventoryBalance {
  id: string
  warehouse_id: string
  warehouse_code: string
  warehouse_name: string
  product_id: string
  sku: string
  product_name: string
  category: string
  unit_cost: string | null
  reorder_point: number
  qty_on_hand: number
  qty_reserved: number
  qty_available: number
  is_low_stock: boolean
  updated_at: string
}

export interface InventoryMovement {
  id: string
  warehouse_id: string
  warehouse_code: string
  product_id: string
  sku: string
  product_name: string
  delta_qty: number
  balance_after: number
  movement_type: MovementType
  reference_type: string
  reference_id: string | null
  operation_id: string | null
  notes: string | null
  created_by: string
  actor_email: string
  created_at: string
}

export interface InventoryDiscrepancy {
  check: 'on_hand' | 'reserved' | 'po_receipt' | 'so_shipment' | 'operation_audit' | 'adjustment_audit'
  warehouse_code: string | null
  sku: string | null
  reference: string | null
  expected: number
  recorded: number
}

export interface POItem {
  id: string
  product_id: string
  sku: string
  product_name: string
  ordered_qty: number
  received_qty: number
  closed_qty: number
  unit_cost: string | null
  line_total: string | null
}

export interface PurchaseOrder {
  id: string
  po_number: string
  supplier_id: string
  supplier_name: string
  warehouse_id: string
  warehouse_code: string
  warehouse_name: string
  status: POStatus
  expected_date: string | null
  notes: string | null
  close_reason: string | null
  total_amount: string | null
  created_by: string
  approved_by: string | null
  approved_at: string | null
  created_at: string
  updated_at: string
  items: POItem[]
}

export interface SOItem {
  id: string
  product_id: string
  sku: string
  product_name: string
  qty: number
  unit_price: string | null
  line_total: string | null
}

export interface SalesOrder {
  id: string
  so_number: string
  warehouse_id: string
  warehouse_code: string
  warehouse_name: string
  customer_name: string
  customer_email: string | null
  status: SOStatus
  notes: string | null
  total_amount: string | null
  created_by: string
  shipped_at: string | null
  created_at: string
  updated_at: string
  items: SOItem[]
}

export interface LowStockItem {
  warehouse_id: string
  warehouse_code: string
  product_id: string
  sku: string
  product_name: string
  qty_on_hand: number
  qty_reserved: number
  qty_available: number
  qty_incoming: number
  reorder_point: number
  reorder_qty: number
}

export interface MovementTrendPoint {
  date: string
  inbound_qty: number
  outbound_qty: number
}

export interface DashboardSummary {
  total_skus: number
  active_warehouses: number
  total_inventory_value: string | null
  low_stock_count: number
  low_stock_page: number
  low_stock_pages: number
  open_purchase_orders: number
  purchase_order_queues: Record<PurchaseOrderQueue, PurchaseOrderQueueSummary>
  pending_sales_orders: number
  low_stock_items: LowStockItem[]
  movement_trend: MovementTrendPoint[]
}

export type PurchaseOrderQueue = 'overdue' | 'approvals' | 'incoming'

export interface PurchaseOrderQueueSummary {
  total: number
  items: {
    id: string
    po_number: string
    supplier_name: string
    warehouse_code: string
    expected_date: string | null
    qty_remaining: number
  }[]
}

export interface AuditLog {
  id: string
  operation_id: string | null
  actor_id: string | null
  actor_email: string
  action: string
  resource_type: string
  resource_id: string
  changes: Record<string, unknown> | null
  created_at: string
}
