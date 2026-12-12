import { cn } from '@/lib/utils'

const BADGE_STYLES: Record<string, string> = {
  DRAFT: 'bg-slate-100 text-slate-700 border-slate-200',
  SUBMITTED: 'bg-amber-50 text-amber-700 border-amber-200',
  APPROVED: 'bg-blue-50 text-blue-700 border-blue-200',
  CONFIRMED: 'bg-blue-50 text-blue-700 border-blue-200',
  PARTIALLY_RECEIVED: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  RECEIVED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  CLOSED: 'bg-slate-100 text-slate-700 border-slate-300',
  SHIPPED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  CANCELLED: 'bg-rose-50 text-rose-700 border-rose-200',
  PO_RECEIPT: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  SO_SHIPMENT: 'bg-rose-50 text-rose-700 border-rose-200',
  ADJUSTMENT: 'bg-amber-50 text-amber-700 border-amber-200',
  TRANSFER_IN: 'bg-cyan-50 text-cyan-700 border-cyan-200',
  TRANSFER_OUT: 'bg-purple-50 text-purple-700 border-purple-200',
  LOW_STOCK: 'bg-rose-50 text-rose-700 border-rose-200',
  HEALTHY: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  admin: 'bg-purple-50 text-purple-700 border-purple-200',
  procurement: 'bg-blue-50 text-blue-700 border-blue-200',
  warehouse: 'bg-amber-50 text-amber-700 border-amber-200',
  viewer: 'bg-slate-100 text-slate-700 border-slate-200',
}

export function StatusBadge({ value, label }: { value: string; label?: string }) {
  const style = BADGE_STYLES[value] ?? 'bg-slate-100 text-slate-700 border-slate-200'
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium',
        style,
      )}
    >
      {label ?? value.replaceAll('_', ' ')}
    </span>
  )
}
