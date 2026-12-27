import { cn } from '@/lib/utils'

/** A small segmented control (single choice), pill style. */
export function Segmented<T extends string>({ value, onChange, options, className, disabled }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; className?: string; disabled?: boolean
}) {
  return (
    <div role="group" className={cn('inline-flex rounded-lg bg-muted p-0.5', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          disabled={disabled}
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={cn(
            'rounded-md px-3 py-1 text-sm transition-colors',
            o.value === value ? 'bg-background font-medium shadow-sm' : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
