import { useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { FileSpreadsheet, KeyRound, Shield } from 'lucide-react'
import { Button, Card, ErrorBanner, FieldLabel, Input } from '@/components/ui/Primitives'
import { ApiError } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { APP_NAME } from '@/lib/branding'
import { COMPANY_DEPLOYMENT, PUBLIC_DEMO_DEPLOYMENT } from '@/lib/deployment'

const demo = COMPANY_DEPLOYMENT ? null : {
  password: 'DemoUser123!',
  accounts: [
  {
    role: 'Admin',
    email: 'admin@supplychainos.dev',
    desc: PUBLIC_DEMO_DEPLOYMENT ? 'Inventory, approvals & audit history' : 'Full system access, approvals & user roles',
    badge: 'bg-purple-50 text-purple-700 border-purple-200',
  },
  {
    role: 'Procurement',
    email: 'procurement@supplychainos.dev',
    desc: 'Suppliers, create & approve Purchase Orders',
    badge: 'bg-blue-50 text-blue-700 border-blue-200',
  },
  {
    role: 'Warehouse',
    email: 'warehouse@supplychainos.dev',
    desc: 'Receive POs, stock adjustments, transfers & ship SOs',
    badge: 'bg-amber-50 text-amber-700 border-amber-200',
  },
  {
    role: 'Viewer',
    email: 'viewer@supplychainos.dev',
    desc: 'Read-only analytics, ledger & audit trail',
    badge: 'bg-slate-100 text-slate-700 border-slate-200',
  },
  ],
}

export function LoginPage() {
  const { login, needsSignIn } = useAuth()
  const navigate = useNavigate()
  const { state } = useLocation()
  const [email, setEmail] = useState(demo?.accounts[0].email ?? '')
  const [password, setPassword] = useState(demo?.password ?? '')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    await performLogin(email, password)
  }

  async function performLogin(targetEmail: string, targetPassword: string) {
    setError(null)
    setSubmitting(true)
    try {
      await login(targetEmail, targetPassword)
      const destination = state?.returnTo
      const safeDestination = typeof destination === 'string' && /^\/(?![/\\])/.test(destination)
      navigate(safeDestination ? destination : '/', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to sign in')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 p-4">
      <div className={demo ? 'grid w-full max-w-4xl gap-6 lg:grid-cols-2' : 'w-full max-w-md'}>
        <Card className="p-8">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
              <FileSpreadsheet className="h-6 w-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900">{APP_NAME}</h1>
              <p className="text-xs text-slate-500">Warehouse &amp; Procurement</p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <ErrorBanner message={error ?? (needsSignIn ? 'Your session expired. Sign in to return to your workspace.' : null)} />
            <div>
              <FieldLabel htmlFor="login-email" required>Work Email</FieldLabel>
              <Input
                id="login-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </div>
            <div>
              <FieldLabel htmlFor="login-password" required>Password</FieldLabel>
              <Input
                id="login-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              <KeyRound className="h-4 w-4" />
              {submitting ? 'Signing in...' : 'Sign In'}
            </Button>
          </form>
        </Card>

        {demo && <Card className="bg-slate-50/95 p-8">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
            <Shield className="h-4 w-4 text-blue-600" />
            One-click demo sign-in
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {PUBLIC_DEMO_DEPLOYMENT
              ? 'Choose a role to explore the shared demo. Use sample data only.'
              : <>Explore the app with a demo account. Password: <code className="rounded bg-slate-200 px-1 py-0.5 text-slate-800">{demo.password}</code></>}
          </p>

          <div className="mt-4 space-y-2.5">
            {demo.accounts.map((acct) => (
              <button
                key={acct.email}
                type="button"
                disabled={submitting}
                onClick={() => void performLogin(acct.email, demo.password)}
                className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white p-3 text-left transition hover:border-blue-400 hover:shadow-sm disabled:opacity-50"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${acct.badge}`}
                    >
                      {acct.role}
                    </span>
                    <span className="text-xs font-medium text-slate-700">{acct.email}</span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{acct.desc}</p>
                </div>
                <span className="text-xs font-semibold text-blue-600">Enter →</span>
              </button>
            ))}
          </div>
        </Card>}
      </div>
    </div>
  )
}
