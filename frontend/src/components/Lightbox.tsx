import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { classColor, prettyClass } from '@/lib/format'
import { cn } from '@/lib/utils'
import { ImageWithBoxes, type BoxItem } from './ImageWithBoxes'

export type LightboxItem = {
  title: string
  src: string
  width?: number | null
  height?: number | null
  boxes: BoxItem[]
  caption?: ReactNode
}

/** Full-size view with the boxes drawn on top, class toggles and ←/→ to move through the list. */
export function Lightbox({ items, index, onIndexChange }: {
  items: LightboxItem[]
  index: number | null
  onIndexChange: (i: number | null) => void
}) {
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const item = index != null ? items[index] : undefined

  useEffect(() => {
    if (index == null) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight' && index < items.length - 1) onIndexChange(index + 1)
      if (e.key === 'ArrowLeft' && index > 0) onIndexChange(index - 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [index, items.length, onIndexChange])

  const classes = useMemo(() => [...new Set(item?.boxes.map((b) => b.class) ?? [])], [item])

  return (
    <Dialog open={index != null} onOpenChange={(o) => !o && onIndexChange(null)}>
      <DialogContent className="max-h-[94vh] w-full gap-3 overflow-y-auto sm:max-w-4xl">
        {item && index != null && (
          <>
            <DialogTitle className="pr-8 break-all">{item.title}</DialogTitle>
            <DialogDescription className="sr-only">Full-size image with detected boxes</DialogDescription>
            <div className="flex justify-center rounded-lg bg-muted/40 p-2">
              <ImageWithBoxes src={item.src} width={item.width} height={item.height} boxes={item.boxes}
                hiddenClasses={hidden} imgClassName="max-h-[62vh] w-auto" alt={item.title} />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5" aria-label="Show or hide defect classes">
                {classes.map((c) => (
                  <button key={c} type="button" aria-pressed={!hidden.has(c)}
                    onClick={() => setHidden((h) => { const n = new Set(h); if (n.has(c)) n.delete(c); else n.add(c); return n })}
                    className={cn('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs',
                      hidden.has(c) ? 'text-muted-foreground line-through opacity-60' : 'bg-background')}>
                    <i className="size-2.5 rounded-sm" style={{ background: classColor(c) }} />
                    {prettyClass(c)}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="icon-sm" disabled={index <= 0} onClick={() => onIndexChange(index - 1)} aria-label="Previous image"><ChevronLeft /></Button>
                <span className="text-sm tabular-nums text-muted-foreground">{index + 1} / {items.length}</span>
                <Button variant="outline" size="icon-sm" disabled={index >= items.length - 1} onClick={() => onIndexChange(index + 1)} aria-label="Next image"><ChevronRight /></Button>
              </div>
            </div>
            {item.caption && <div className="text-sm text-muted-foreground">{item.caption}</div>}
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
