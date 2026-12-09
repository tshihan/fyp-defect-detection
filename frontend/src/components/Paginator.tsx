import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'

export function usePagination<T>(items: T[], size: number, resetKey?: unknown) {
  // The page belongs to one resetKey (e.g. the selected filter); a new key starts again at page 1
  const [state, setState] = useState({ key: resetKey, page: 1 })
  const pageCount = Math.max(1, Math.ceil(items.length / size))
  const current = Math.min(state.key === resetKey ? state.page : 1, pageCount)
  const setPage = (page: number) => setState({ key: resetKey, page })
  return { page: current, setPage, pageCount, slice: items.slice((current - 1) * size, current * size) }
}

export function Paginator({ page, pageCount, onPage }: { page: number; pageCount: number; onPage: (p: number) => void }) {
  if (pageCount <= 1) return null
  return (
    <div className="flex items-center justify-center gap-2 pt-2 text-sm">
      <Button variant="outline" size="icon-sm" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">
        <ChevronLeft />
      </Button>
      <span className="tabular-nums text-muted-foreground">Page {page} of {pageCount}</span>
      <Button variant="outline" size="icon-sm" disabled={page >= pageCount} onClick={() => onPage(page + 1)} aria-label="Next page">
        <ChevronRight />
      </Button>
    </div>
  )
}
