import { lazy, type ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { ResumeSessionDialog } from '@/components/layout/ResumeSessionDialog'
import { Button, ErrorBanner } from '@/components/ui/Primitives'
import { ApiError } from '@/lib/api'
import { AuthProvider, useAuth } from '@/lib/auth'
import { PUBLIC_DEMO_DEPLOYMENT } from '@/lib/deployment'
import { LoginPage } from '@/pages/LoginPage'

const AuditLogsPage = lazy(() => import('@/pages/AuditLogsPage').then((page) => ({ default: page.AuditLogsPage })))
const DashboardPage = lazy(() => import('@/pages/DashboardPage').then((page) => ({ default: page.DashboardPage })))
const InventoryPage = lazy(() => import('@/pages/InventoryPage').then((page) => ({ default: page.InventoryPage })))
const ProductsPage = lazy(() => import('@/pages/ProductsPage').then((page) => ({ default: page.ProductsPage })))
const PurchaseOrdersPage = lazy(() => import('@/pages/PurchaseOrdersPage').then((page) => ({ default: page.PurchaseOrdersPage })))
const SalesOrdersPage = lazy(() => import('@/pages/SalesOrdersPage').then((page) => ({ default: page.SalesOrdersPage })))
const SuppliersPage = lazy(() => import('@/pages/SuppliersPage').then((page) => ({ default: page.SuppliersPage })))
const UsersPage = lazy(() => import('@/pages/UsersPage').then((page) => ({ default: page.UsersPage })))
const WarehousesPage = lazy(() => import('@/pages/WarehousesPage').then((page) => ({ default: page.WarehousesPage })))

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      networkMode: 'always',
      retry: (attempt, error) => attempt < 1 && (
        !(error instanceof ApiError) || error.status === 0 || error.status >= 500
      ),
    },
    mutations: { networkMode: 'always' },
  },
})

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading, profileError, needsSignIn, retryProfile, logout } = useAuth()
  const location = useLocation()
  if (loading) {
    return (
      <div role="status" className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading workspace...
      </div>
    )
  }
  if (profileError) {
    return (
      <main className="mx-auto max-w-md space-y-3 p-6">
        <ErrorBanner message="Could not load your workspace session." />
        <div className="flex gap-2">
          <Button onClick={retryProfile}>Retry session</Button>
          <Button variant="outline" onClick={logout}>Return to sign-in</Button>
        </div>
      </main>
    )
  }
  if (!user) {
    return <Navigate to="/login" replace state={{
      returnTo: location.pathname + location.search + location.hash,
    }} />
  }
  return (
    <>
      <div key={user.id + ':' + user.role}>{children}</div>
      {needsSignIn && <ResumeSessionDialog />}
    </>
  )
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="purchase-orders" element={<PurchaseOrdersPage />} />
              <Route path="sales-orders" element={<SalesOrdersPage />} />
              <Route path="products" element={<ProductsPage />} />
              <Route path="suppliers" element={<SuppliersPage />} />
              <Route path="warehouses" element={<WarehousesPage />} />
              <Route path="audit-logs" element={<AuditLogsPage />} />
              {!PUBLIC_DEMO_DEPLOYMENT && <Route path="users" element={<UsersPage />} />}
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}

export default App
