import { useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowDown,
  ArrowRight,
  ClipboardList,
  Eye,
  EyeOff,
  FileSpreadsheet,
  ShieldCheck,
  Warehouse,
} from 'lucide-react'
import warehouseAisle from '@/assets/warehouse-aisle.webp'
import { Button, ErrorBanner, Input } from '@/components/ui/Primitives'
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
      description: PUBLIC_DEMO_DEPLOYMENT ? 'Review approvals and audit history' : 'Manage access and review approvals',
      icon: ShieldCheck,
      color: 'bg-violet-100 text-violet-800',
    },
    {
      role: 'Procurement',
      email: 'procurement@supplychainos.dev',
      description: 'Create and approve purchase orders',
      icon: ClipboardList,
      color: 'bg-blue-100 text-blue-800',
    },
    {
      role: 'Warehouse',
      email: 'warehouse@supplychainos.dev',
      description: 'Receive orders and manage stock',
      icon: Warehouse,
      color: 'bg-amber-100 text-amber-900',
    },
    {
      role: 'Viewer',
      email: 'viewer@supplychainos.dev',
      description: 'Browse inventory and dashboards',
      icon: Eye,
      color: 'bg-slate-200 text-slate-800',
    },
  ],
}

type LoginError = { source: 'form' | 'demo'; message: string }

export function LoginPage() {
  const { login, needsSignIn } = useAuth()
  const navigate = useNavigate()
  const { state } = useLocation()
  const [email, setEmail] = useState(demo?.accounts[0].email ?? '')
  const [password, setPassword] = useState(demo?.password ?? '')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<LoginError | null>(null)
  const [pending, setPending] = useState<string | null>(null)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void performLogin(email, password)
  }

  async function performLogin(targetEmail: string, targetPassword: string, demoRole?: string) {
    if (pending) return
    setError(null)
    setPending(demoRole ?? 'form')
    try {
      await login(targetEmail, targetPassword)
      const destination = state?.returnTo
      const safeDestination = typeof destination === 'string' && /^\/(?![/\\])/.test(destination)
      navigate(safeDestination ? destination : '/', { replace: true })
    } catch (err) {
      setError({
        source: demoRole ? 'demo' : 'form',
        message: err instanceof ApiError ? err.message : 'Unable to sign in. Please try again.',
      })
    } finally {
      setPending(null)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-[#eef3f9] px-4 py-6 sm:px-8 sm:py-12">
      <div className={demo
        ? 'grid w-full max-w-5xl overflow-hidden rounded-3xl bg-white shadow-xl shadow-slate-900/10 ring-1 ring-slate-900/5 md:grid-cols-[0.9fr_1.1fr]'
        : 'w-full max-w-md rounded-3xl bg-white shadow-xl shadow-slate-900/10 ring-1 ring-slate-900/5'
      }>
        <section aria-labelledby="sign-in-heading" className="flex flex-col justify-center p-6 sm:p-9 lg:p-12">
          <div className="flex items-center gap-3">
            <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-blue-700 text-white">
              <FileSpreadsheet aria-hidden="true" className="size-5" />
            </span>
            <div>
              <p className="text-base font-bold text-slate-950">{APP_NAME}</p>
              <p className="text-xs text-slate-600">Warehouse &amp; Procurement</p>
            </div>
          </div>

          <h1 id="sign-in-heading" className="mt-9 text-3xl font-bold tracking-tight text-slate-950 sm:mt-12 sm:text-4xl">
            Sign in
          </h1>
          <p className="mt-2 text-sm leading-6 text-slate-600">Use your work account to open your workspace.</p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-5">
            <ErrorBanner message={error?.source === 'form' ? error.message : null} />
            {needsSignIn && error?.source !== 'form' && (
              <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
                Your session expired. Sign in to return to your workspace.
              </p>
            )}
            <div>
              <label htmlFor="login-email" className="mb-2 block text-sm font-medium text-slate-800">Work email</label>
              <Input
                id="login-email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                required
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                className="h-12 text-base"
              />
            </div>
            <div>
              <label htmlFor="login-password" className="mb-2 block text-sm font-medium text-slate-800">Password</label>
              <div className="relative">
                <Input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                  autoComplete="current-password"
                  className="h-12 pr-14 text-base"
                />
                <button
                  type="button"
                  aria-controls="login-password"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((visible) => !visible)}
                  className="absolute inset-y-0 right-0 grid w-12 place-items-center rounded-r-lg text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-600"
                >
                  {showPassword ? <EyeOff aria-hidden="true" className="size-5" /> : <Eye aria-hidden="true" className="size-5" />}
                </button>
              </div>
            </div>
            <Button type="submit" className="h-12 w-full gap-2 bg-blue-700 hover:bg-blue-800" disabled={pending !== null}>
              {pending === 'form' ? 'Signing in…' : 'Sign in'}
              <ArrowRight aria-hidden="true" className="size-4" />
            </Button>
          </form>

          {demo && (
            <a
              href="#demo-roles"
              className="mt-5 inline-flex min-h-11 items-center gap-2 self-start rounded text-sm font-semibold text-blue-700 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 md:hidden"
            >
              Explore the demo
              <ArrowDown aria-hidden="true" className="size-4" />
            </a>
          )}
        </section>

        {demo && (
          <section
            id="demo-roles"
            aria-labelledby="demo-heading"
            tabIndex={-1}
            className="bg-slate-900 text-white"
          >
            {/* Warehouse photograph by Ashley on Unsplash (28b8xlTT5t4). */}
            <img
              src={warehouseAisle}
              width={1100}
              height={590}
              alt=""
              className="hidden h-40 w-full object-cover object-[center_52%] sm:block lg:h-48"
            />
            <div className="p-6 sm:px-9 sm:py-8">
              <h2 id="demo-heading" className="text-2xl font-semibold tracking-tight">Explore the demo</h2>
              <p className="mt-2 text-sm leading-6 text-slate-300">
                Choose a role to sign in with one click. Use sample data only.
              </p>
              {error?.source === 'demo' && <div className="mt-4"><ErrorBanner message={error.message} /></div>}

              <ul className="mt-5 space-y-2.5">
                {demo.accounts.map((account) => {
                  const Icon = account.icon
                  const roleId = 'demo-' + account.role.toLowerCase()
                  return (
                    <li key={account.role}>
                      <button
                        type="button"
                        aria-labelledby={roleId}
                        aria-describedby={roleId + '-description'}
                        disabled={pending !== null}
                        onClick={() => void performLogin(account.email, demo.password, account.role)}
                        className="group flex min-h-16 w-full items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-left transition-colors hover:border-blue-300/60 hover:bg-white/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-300 disabled:cursor-wait disabled:opacity-70"
                      >
                        <span className={'grid size-9 shrink-0 place-items-center rounded-lg ' + account.color}>
                          <Icon aria-hidden="true" className="size-[18px]" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span id={roleId} className="block text-sm font-semibold">{account.role}</span>
                          <span id={roleId + '-description'} className="mt-0.5 block text-xs leading-4 text-slate-300">
                            {pending === account.role ? 'Signing in…' : account.description}
                          </span>
                        </span>
                        <ArrowRight aria-hidden="true" className="size-4 shrink-0 text-slate-300 group-hover:text-white" />
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          </section>
        )}
      </div>
    </main>
  )
}
