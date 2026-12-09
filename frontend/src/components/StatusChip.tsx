import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

const TONES = {
  defect: 'bg-defect/10 text-defect',
  pass: 'bg-pass/10 text-pass',
  warn: 'bg-warn/10 text-warn',
  info: 'bg-primary/10 text-primary',
  neutral: 'bg-muted text-muted-foreground',
} as const
export type Tone = keyof typeof TONES

export function StatusChip({ tone = 'neutral', icon, children, className }: {
  tone?: Tone; icon?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', TONES[tone], className)}>
      {icon}
      {children}
    </span>
  )
}

/** Maps the backend's colour words to a tone. */
export function toneOf(color: string | undefined): Tone {
  switch (color) {
    case 'green': case 'good': return 'pass'
    case 'red': case 'bad': return 'defect'
    case 'orange': return 'warn'
    case 'blue': return 'info'
    default: return 'neutral'
  }
}
