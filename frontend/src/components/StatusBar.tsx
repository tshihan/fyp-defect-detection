import { cn } from '@/lib/utils'

export type BarSegment = { key: string; label: string; count: number; color: string }

/** One bar split by status, with a legend underneath. With onSelect, the legend entries filter. */
export function StatusBar({ parts, active, onSelect }: {
  parts: BarSegment[]; active?: string | null; onSelect?: (key: string | null) => void
}) {
  const total = parts.reduce((n, p) => n + p.count, 0) || 1
  return (
    <div>
      <div className="flex h-7 gap-0.5 overflow-hidden rounded-md" role="img"
        aria-label={parts.map((p) => `${p.label}: ${p.count}`).join(', ')}>
        {parts.map((p) => (
          <div key={p.key} style={{ flex: p.count / total, background: p.color }}
            className={cn('transition-opacity', active && active !== p.key && 'opacity-30')} />
        ))}
      </div>
      <div className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
        {parts.map((p) => {
          const inner = (
            <>
              <i className="size-3 rounded-[3px]" style={{ background: p.color }} /> {p.label} <b>{p.count}</b>
            </>
          )
          return onSelect ? (
            <button key={p.key} type="button" aria-pressed={active === p.key}
              onClick={() => onSelect(active === p.key ? null : p.key)}
              className={cn('inline-flex items-center gap-2 rounded px-1 hover:bg-muted', active === p.key && 'bg-muted font-medium')}>
              {inner}
            </button>
          ) : (
            <span key={p.key} className="inline-flex items-center gap-2">{inner}</span>
          )
        })}
      </div>
    </div>
  )
}
