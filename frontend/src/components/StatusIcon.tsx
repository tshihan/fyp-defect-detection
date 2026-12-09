import { Check, Minus, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/**
 * Filled status icon. Accepts the backend's icon names (check_circle, cancel, warning, radio_button_unchecked)
 * and colour words (green, red, orange, gray). Green and red only ever mean pass / defect.
 */
export function StatusIcon({ icon, className }: { icon: string; className?: string }) {
  const base = cn('grid size-5 shrink-0 place-items-center rounded-full', className)
  if (icon === 'check_circle' || icon === 'green') return <span className={cn(base, 'bg-pass text-white')}><Check className="size-3.5" strokeWidth={3} /></span>
  if (icon === 'cancel' || icon === 'red') return <span className={cn(base, 'bg-defect text-white')}><X className="size-3.5" strokeWidth={3} /></span>
  if (icon === 'warning' || icon === 'orange') return <span className={cn(base, 'bg-warn text-white')}><span className="text-xs leading-none font-bold">{icon === 'orange' ? '?' : '!'}</span></span>
  if (icon === 'gray') return <span className={cn(base, 'bg-muted-foreground/60 text-white')}><Minus className="size-3.5" strokeWidth={3} /></span>
  return <span className={cn(base, 'border-2 border-muted-foreground/50')} />
}

export function CheckRow({ icon, title, detail, children }: { icon: string; title: string; detail: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3">
      <StatusIcon icon={icon} className="mt-0.5" />
      <div className="min-w-0 text-sm">
        <div className="font-medium">{title}</div>
        <div className="text-muted-foreground">{detail}</div>
        {children}
      </div>
    </li>
  )
}
