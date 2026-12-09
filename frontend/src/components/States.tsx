import { AlertTriangle, Inbox, Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export function Loading({ label = 'Loading…', className }: { label?: string; className?: string }) {
  return (
    <div className={cn('flex items-center gap-2 py-10 text-sm text-muted-foreground', className)}>
      <Loader2 className="size-4 animate-spin" /> {label}
    </div>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed p-10 text-center">
      <Inbox className="size-6 text-muted-foreground" />
      <div className="font-medium">{title}</div>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
      {action}
    </div>
  )
}

export function ErrorState({ error, title = 'Something went wrong' }: { error: unknown; title?: string }) {
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div className="flex items-start gap-3 rounded-xl border border-defect/30 bg-defect/5 p-4 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-defect" />
      <div>
        <div className="font-medium text-defect">{title}</div>
        <div className="text-muted-foreground">{msg}</div>
      </div>
    </div>
  )
}

/** Renders loading / error / empty states around a query result. */
export function Async<T>({
  query, children,
}: {
  query: { data: T | undefined; isPending: boolean; isError: boolean; error: unknown }
  children: (data: T) => ReactNode
}) {
  if (query.isPending) return <Loading />
  if (query.isError) return <ErrorState error={query.error} />
  return <>{children(query.data as T)}</>
}
