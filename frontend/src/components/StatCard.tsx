import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export function StatCard({ label, value, hint, tone }: {
  label: string; value: ReactNode; hint?: string; tone?: 'defect' | 'pass' | 'warn'
}) {
  return (
    <div className="rounded-xl border bg-card p-4" title={hint}>
      <div className="text-sm text-muted-foreground">{label}</div>
      <div className={cn('mt-1 text-2xl font-semibold tabular-nums', tone && `text-${tone}`)}>{value}</div>
    </div>
  )
}
