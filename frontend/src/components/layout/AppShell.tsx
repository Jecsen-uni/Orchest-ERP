import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  Boxes,
  Building2,
  ClipboardCheck,
  FileSpreadsheet,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  ShieldCheck,
  ShoppingCart,
  Truck,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from '@/lib/auth'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { LoadBoundary } from '@/components/ui/LoadBoundary'
import { APP_NAME } from '@/lib/branding'
import { PUBLIC_DEMO_DEPLOYMENT } from '@/lib/deployment'
import { cn } from '@/lib/utils'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/inventory', label: 'Inventory & Ledger', icon: Boxes },
  { to: '/purchase-orders', label: 'Purchase Orders', icon: ClipboardCheck },
  { to: '/sales-orders', label: 'Sales Orders', icon: ShoppingCart },
  { to: '/products', label: 'Products (SKUs)', icon: Package },
  { to: '/suppliers', label: 'Suppliers', icon: Truck },
  { to: '/warehouses', label: 'Warehouses', icon: Building2 },
  { to: '/audit-logs', label: 'Audit Trail', icon: ShieldCheck },
  { to: '/users', label: 'Team & Roles', icon: Users, adminOnly: true },
]

export function AppShell() {
  const { user, logout, canReadGlobalAudit } = useAuth()
  const { pathname } = useLocation()
  const [mobileOpen, setMobileOpen] = useState(false)

  const visibleNavItems = NAV_ITEMS.filter(
    (item) => (!item.adminOnly || (user?.role === 'admin' && !PUBLIC_DEMO_DEPLOYMENT)) && (
      item.to !== '/audit-logs' || canReadGlobalAudit
    ),
  )

  const sidebarContent = (
    <div className="flex h-full flex-col bg-slate-900 text-slate-200">
      <div className="flex items-center gap-2.5 border-b border-slate-800 px-5 py-4">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white shadow-sm">
          <FileSpreadsheet className="h-5 w-5" />
        </div>
        <div>
          <div className="text-sm font-bold tracking-tight text-white">{APP_NAME}</div>
          <div className="text-[11px] text-slate-400">Warehouse &amp; Procurement</div>
        </div>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {visibleNavItems.map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white',
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {item.label}
            </NavLink>
          )
        })}
      </nav>

      <div className="border-t border-slate-800 p-4">
        <div className="rounded-lg bg-slate-800/70 p-3">
          <div className="truncate text-xs font-semibold text-white">{user?.full_name}</div>
          <div className="mt-0.5 truncate text-[11px] text-slate-400">{user?.email}</div>
          <div className="mt-2 flex items-center justify-between">
            {user && <StatusBadge value={user.role} />}
            <button
              type="button"
              onClick={logout}
              className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"
              title="Sign out"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </div>
    </div>
  )

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile Sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64">{sidebarContent}</div>
          <div
            className="flex-1 bg-slate-900/50"
            onClick={() => setMobileOpen(false)}
          >
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation"
              className="m-3 rounded-lg bg-white p-2 text-slate-700 shadow"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/95 px-4 py-3 backdrop-blur-sm lg:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
            aria-expanded={mobileOpen}
            className="grid size-11 place-items-center rounded-lg text-slate-600 hover:bg-slate-100"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-bold text-slate-900">{APP_NAME}</span>
          {user && <StatusBadge value={user.role} />}
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <LoadBoundary key={pathname} label="this page"><Outlet /></LoadBoundary>
        </main>
      </div>
    </div>
  )
}
