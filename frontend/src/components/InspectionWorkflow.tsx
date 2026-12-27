import { Check } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

const steps = ['Inspect', 'Choose images', 'Review & collect'] as const

export function InspectionWorkflow({ step }: { step: (typeof steps)[number] }) {
  const current = steps.indexOf(step)
  return (
    <ol aria-label="Inspection workflow" className="mb-5 grid grid-cols-3 gap-2 text-xs sm:gap-4 sm:text-sm">
      {steps.map((name, index) => (
        <li key={name} aria-current={index === current ? 'step' : undefined}
          className={cn('flex items-center gap-2 border-b-2 pb-2', index === current
            ? 'border-primary font-semibold text-foreground' : 'border-border text-muted-foreground')}>
          <span className={cn('grid size-6 shrink-0 place-items-center rounded-full text-xs tabular-nums',
            index === current ? 'bg-primary text-primary-foreground' : 'bg-muted')}>
            {index < current ? <><Check className="size-3.5" /><span className="sr-only">Completed</span></> : index + 1}
          </span>
          {name}
        </li>
      ))}
    </ol>
  )
}

export function InspectionAction({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-primary/5 px-5 py-4">
      <div className="max-w-2xl">
        <h2 className="font-semibold">{title}</h2>
        <div className="mt-1 text-sm text-muted-foreground">{children}</div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </section>
  )
}
