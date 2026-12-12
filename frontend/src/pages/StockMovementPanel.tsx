import { lazy, useEffect, useRef, useState } from 'react'
import { LoadBoundary } from '@/components/ui/LoadBoundary'
import { Card } from '@/components/ui/Primitives'
import type { MovementTrendPoint } from '@/types/erp'

const StockMovementChart = lazy(() => import('./StockMovementChart'))

export function StockMovementPanel({ data }: { data: MovementTrendPoint[] }) {
  const panel = useRef<HTMLElement>(null)
  const [nearViewport, setNearViewport] = useState(false)
  useEffect(() => {
    const target = panel.current
    if (!target || typeof IntersectionObserver === 'undefined') {
      setNearViewport(true)
      return
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setNearViewport(true)
        observer.disconnect()
      }
    }, { rootMargin: '160px' })
    observer.observe(target)
    return () => observer.disconnect()
  }, [])

  return (
    <Card className="p-5">
      <section aria-labelledby="movement-heading" ref={panel}>
        <h2 id="movement-heading" className="text-base font-semibold text-slate-900">Stock movements (14 days)</h2>
        <div className="mt-4 h-72 min-w-0">
          {nearViewport && <LoadBoundary label="the stock movement chart"><StockMovementChart data={data} /></LoadBoundary>}
        </div>
      </section>
    </Card>
  )
}
