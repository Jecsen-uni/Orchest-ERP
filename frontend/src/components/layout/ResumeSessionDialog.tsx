import { useState, type FormEvent } from 'react'
import { Button, ErrorBanner, FieldLabel, Input, Modal } from '@/components/ui/Primitives'
import { ApiError } from '@/lib/api'
import { useAuth } from '@/lib/auth'

export function ResumeSessionDialog() {
  const { user, resumeSession, logout } = useAuth()
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      await resumeSession(password)
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : 'Could not sign in. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal open title="Session expired"
      subtitle={'Sign in again as ' + user?.email + ' to continue where you left off.'}>
      <form onSubmit={signIn} className="space-y-4">
        <ErrorBanner message={error} />
        <div>
          <FieldLabel htmlFor="resume-password" required>Password</FieldLabel>
          <Input id="resume-password" name="password" type="password" autoComplete="current-password"
            value={password} onChange={(event) => setPassword(event.target.value)}
            required disabled={submitting} />
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" disabled={submitting} onClick={logout}>Sign out</Button>
          <Button type="submit" disabled={submitting}>{submitting ? 'Signing in…' : 'Sign in again'}</Button>
        </div>
      </form>
    </Modal>
  )
}
