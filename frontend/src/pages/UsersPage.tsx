import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ColumnDef } from '@tanstack/react-table'
import { ShieldAlert } from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { QueryTable } from '@/components/ui/DataTable'
import { Button, Card, ErrorBanner, FieldLabel, Input, Modal, Select } from '@/components/ui/Primitives'
import { ApiError, apiFetch } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { COMPANY_DEPLOYMENT } from '@/lib/deployment'
import { formatDateTime } from '@/lib/utils'
import type { User, UserRole } from '@/types/erp'

const ROLES: UserRole[] = ['admin', 'procurement', 'warehouse', 'viewer']
const EMPTY_ACCOUNT = { full_name: '', email: '', password: '', role: 'viewer' as UserRole }

export function UsersPage() {
  const { user: currentUser, hasRole } = useAuth()
  const isAdmin = hasRole('admin')
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [addOpen, setAddOpen] = useState(false)
  const [account, setAccount] = useState(EMPTY_ACCOUNT)

  const usersQuery = useQuery({
    queryKey: ['admin-users'],
    enabled: isAdmin,
    queryFn: () => apiFetch<User[]>('/auth/users'),
  })

  const updateMutation = useMutation({
    mutationFn: ({
      userId,
      role,
      is_active,
    }: {
      userId: string
      role: UserRole
      is_active: boolean
    }) =>
      apiFetch<User>(`/auth/users/${userId}`, {
        method: 'PATCH',
        body: JSON.stringify({ role, is_active }),
      }),
    onSuccess: () => {
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      void queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to update user'),
  })

  const createUser = useMutation({
    mutationFn: () => apiFetch<User>('/auth/users', { method: 'POST', body: JSON.stringify(account) }),
    onSuccess: () => {
      setAddOpen(false)
      setAccount(EMPTY_ACCOUNT)
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      void queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
    },
  })

  function closeAddUser() {
    if (createUser.isPending) return
    createUser.reset()
    setAccount(EMPTY_ACCOUNT)
    setAddOpen(false)
  }

  if (!isAdmin) {
    return (
      <Card className="flex flex-col items-center justify-center p-12 text-center">
        <ShieldAlert className="h-10 w-10 text-amber-500" />
        <h1 className="mt-3 text-lg font-bold text-slate-900">Admin Role Required</h1>
        <p className="mt-1 max-w-md text-sm text-slate-500">
          Only administrators can manage team accounts.
        </p>
      </Card>
    )
  }

  const columns: ColumnDef<User, unknown>[] = [
    {
      accessorKey: 'full_name',
      header: 'User',
      cell: ({ row }) => (
        <div>
          <div className="font-semibold text-slate-900">{row.original.full_name}</div>
          <div className="text-xs text-slate-500">{row.original.email}</div>
        </div>
      ),
    },
    {
      accessorKey: 'role',
      header: 'Role Assignment',
      cell: ({ row }) => {
        const isSelf = row.original.id === currentUser?.id
        return (
          <div className="flex items-center gap-2">
            <Select
              value={row.original.role}
              disabled={isSelf || updateMutation.isPending}
              onChange={(e) =>
                updateMutation.mutate({
                  userId: row.original.id,
                  role: e.target.value as UserRole,
                  is_active: row.original.is_active,
                })
              }
              className="w-40 py-1 text-xs"
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r.toUpperCase()}
                </option>
              ))}
            </Select>
            {isSelf && <span className="text-[11px] text-slate-400">(You)</span>}
          </div>
        )
      },
    },
    {
      accessorKey: 'is_active',
      header: 'Status',
      cell: ({ row }) => {
        const isSelf = row.original.id === currentUser?.id
        return (
          <button
            type="button"
            disabled={isSelf || updateMutation.isPending}
            onClick={() =>
              updateMutation.mutate({
                userId: row.original.id,
                role: row.original.role,
                is_active: !row.original.is_active,
              })
            }
            className="disabled:cursor-not-allowed disabled:opacity-60"
            title={isSelf ? 'Cannot deactivate your own active account' : 'Toggle account active status'}
          >
            <StatusBadge
              value={row.original.is_active ? 'HEALTHY' : 'CANCELLED'}
              label={row.original.is_active ? 'Active' : 'Disabled'}
            />
          </button>
        )
      },
    },
    {
      accessorKey: 'created_at',
      header: 'Joined',
      cell: ({ row }) => <span className="text-xs">{formatDateTime(row.original.created_at)}</span>,
    },
  ]

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Team &amp; RBAC Roles</h1>
        {COMPANY_DEPLOYMENT && <Button onClick={() => setAddOpen(true)}>Add user</Button>}
      </div>

      <ErrorBanner message={error} />

      <QueryTable
        columns={columns}
        query={usersQuery}
        label="users"
      />

      <Modal open={addOpen} onClose={closeAddUser} title="Add company user">
        <form className="space-y-4" onSubmit={(event) => {
          event.preventDefault()
          if (!createUser.isPending) createUser.mutate()
        }}>
          <ErrorBanner message={createUser.error instanceof ApiError ? createUser.error.message
            : createUser.error && 'Could not create the account.'} />
          <div>
            <FieldLabel htmlFor="account-name" required>Name</FieldLabel>
            <Input id="account-name" required minLength={2} maxLength={120} value={account.full_name}
              onChange={(event) => setAccount({ ...account, full_name: event.target.value })} />
          </div>
          <div>
            <FieldLabel htmlFor="account-email" required>Work email</FieldLabel>
            <Input id="account-email" type="email" required autoComplete="off" value={account.email}
              onChange={(event) => setAccount({ ...account, email: event.target.value })} />
          </div>
          <div>
            <FieldLabel htmlFor="account-role" required>Role</FieldLabel>
            <Select id="account-role" value={account.role}
              onChange={(event) => setAccount({ ...account, role: event.target.value as UserRole })}>
              {ROLES.map((role) => <option key={role} value={role}>{role}</option>)}
            </Select>
          </div>
          <div>
            <FieldLabel htmlFor="account-password" required>Initial password</FieldLabel>
            <Input id="account-password" type="password" autoComplete="new-password" required
              minLength={16} maxLength={128} value={account.password}
              onChange={(event) => setAccount({ ...account, password: event.target.value })} />
            <p className="mt-1 text-xs text-slate-600">Use at least 16 characters.</p>
          </div>
          <div className="flex justify-end">
            <Button type="submit" disabled={createUser.isPending}>
              {createUser.isPending ? 'Creating…' : 'Create account'}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
