import { Component, Suspense, type ReactNode } from 'react'
import { Button, ErrorBanner } from '@/components/ui/Primitives'

export class LoadBoundary extends Component<{
  label: string
  children: ReactNode
}, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    const { label, children } = this.props
    if (this.state.failed) {
      return (
        <div className="space-y-2">
          <ErrorBanner message={'Could not open ' + label + '.'} />
          <Button variant="outline" size="sm" onClick={() => window.location.reload()}>Reload page</Button>
        </div>
      )
    }
    return (
      <Suspense fallback={<p role="status" className="text-sm text-slate-600">Loading {label}…</p>}>
        {children}
      </Suspense>
    )
  }
}
