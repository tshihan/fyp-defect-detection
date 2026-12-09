import { ChevronLeft, ChevronRight, Download, Pencil, SquareCheck, SquarePlus, SquareX } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate, useLocation, useParams } from 'react-router'
import { useEffect } from 'react'
import { useBatchDetail, useBatches, useReviewImage } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { ImageWithBoxes } from '@/components/ImageWithBoxes'
import { MasterDetail } from '@/components/MasterDetail'
import { StatusBar } from '@/components/StatusBar'
import { Async, EmptyState, Loading } from '@/components/States'
import { Button, buttonVariants } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { formatDate, plural } from '@/lib/format'
import { cn } from '@/lib/utils'

const CHIPS = 30
// What the reviewer did with each box. Blue / red / green / purple are about the review, not pass / defect.
const BOX_COLOR = { kept: '#2a78d6', removed: '#d62728', added: '#21a050', changed: '#9646c8' } as const
const GROUP: Record<string, { icon: ReactNode; tone: string; bar: string }> = {
  agreed: { icon: <SquareCheck className="size-5" />, tone: 'text-pass', bar: '#158237' },
  missed: { icon: <SquarePlus className="size-5" />, tone: 'text-warn', bar: '#b26a00' },
  non_defect: { icon: <SquareX className="size-5" />, tone: 'text-defect', bar: '#b3261e' },
  redrawn: { icon: <Pencil className="size-5" />, tone: 'text-primary', bar: '#2f5f8f' },
}

function BatchList({ batches, current }: { batches: S['BatchListItem'][]; current: string }) {
  return (
    <ul className="space-y-2" aria-label="Review batches">
      {batches.map((b) => (
        <li key={b.export}>
          <AppLink to={`/audit/reviews/${b.export}`} aria-current={b.export === current ? 'true' : undefined}
            className={cn('block rounded-lg border p-3 transition-colors hover:border-primary', b.export === current && 'border-primary bg-primary/5')}>
            <b className="text-[15px]">{formatDate(b.time, false) || b.export}</b>
            <span className="block text-[13px] text-muted-foreground">{b.time ? formatDate(b.time).split(', ')[1] : ''} · {plural(b.images, 'image')}</span>
            <span className="block text-[13px] text-muted-foreground">{b.reviewers.join(', ')}</span>
          </AppLink>
        </li>
      ))}
    </ul>
  )
}

function ImageDialog({ domain, exportId, names, index, onIndex }: {
  domain: string; exportId: string; names: { image: string; short: string }[]; index: number | null; onIndex: (i: number | null) => void
}) {
  const name = index != null ? names[index] : undefined
  const detail = useReviewImage(domain, exportId, name?.image)
  const d = detail.data
  return (
    <Dialog open={index != null} onOpenChange={(o) => !o && onIndex(null)}>
      <DialogContent className="max-h-[94vh] w-full gap-3 overflow-y-auto sm:max-w-4xl">
        <DialogTitle className="pr-8">{d?.head ?? name?.short ?? ''}</DialogTitle>
        <DialogDescription>{d ? `${d.reviewer} · ${d.reviewed_at} · ${d.short}` : 'Loading…'}</DialogDescription>
        {detail.isPending ? <Loading /> : d && (
          <>
            {d.image_url ? (
              <div className="grid gap-3 sm:grid-cols-2">
                {([['What the AI drew', d.predicted], ["Reviewer's final boxes", d.final]] as const).map(([title, boxes]) => (
                  <figure key={title} className="space-y-1">
                    <figcaption className="text-sm font-medium">{title}</figcaption>
                    <ImageWithBoxes src={d.image_url!} width={d.image_width} height={d.image_height} alt={title}
                      boxes={boxes.map((b) => ({ class: b.class, xyxy: b.xyxy, confidence: b.confidence, color: BOX_COLOR[b.status as keyof typeof BOX_COLOR] }))}
                      className="block w-full" showLabels={false} />
                  </figure>
                ))}
              </div>
            ) : <p className="text-sm text-muted-foreground">The image is no longer available.</p>}
            <p className="text-sm">
              <span style={{ color: BOX_COLOR.kept }}>Blue: kept</span> · <span style={{ color: BOX_COLOR.removed }}>red: deleted</span> ·{' '}
              <span style={{ color: BOX_COLOR.added }}>green: drawn new</span> · <span style={{ color: BOX_COLOR.changed }}>purple: class changed</span>
            </p>
            <dl className="grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-3 rounded-lg bg-muted/50 p-3">
              {d.fields.map((f) => <div key={f.label}><dt className="text-xs text-muted-foreground">{f.label}</dt><dd><code className="text-[13px] break-all">{f.value}</code></dd></div>)}
            </dl>
            <div className="flex items-center justify-end gap-2">
              <Button variant="outline" size="icon-sm" disabled={index === 0} onClick={() => onIndex(index! - 1)} aria-label="Previous image"><ChevronLeft /></Button>
              <span className="text-sm tabular-nums text-muted-foreground">{index! + 1} / {names.length}</span>
              <Button variant="outline" size="icon-sm" disabled={index === names.length - 1} onClick={() => onIndex(index! + 1)} aria-label="Next image"><ChevronRight /></Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

function Groups({ b, domain }: { b: S['BatchDetail']; domain: string }) {
  const [open, setOpen] = useState<string | null>(null)
  const [all, setAll] = useState<Set<string>>(new Set())
  const [pick, setPick] = useState<{ group: string; index: number } | null>(null)
  const top = Math.max(1, ...b.groups.map((g) => g.images.length))
  const sorted = (g: S['Group']) => [...g.images].sort((x, y) => x.short.localeCompare(y.short))
  const names = pick ? sorted(b.groups.find((g) => g.verdict === pick.group)!) : []
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">Each image</h2>
      <ul className="divide-y rounded-xl border">
        {b.groups.map((g) => {
          const s = GROUP[g.verdict] ?? GROUP.redrawn
          const imgs = sorted(g)
          const empty = !imgs.length
          const isOpen = open === g.verdict && !empty
          const shown = all.has(g.verdict) ? imgs : imgs.slice(0, CHIPS)
          return (
            <li key={g.verdict} className={cn(empty && 'opacity-55')}>
              <button type="button" disabled={empty} aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : g.verdict)}
                className="grid w-full grid-cols-[auto_minmax(0,1fr)_minmax(60px,160px)_auto] items-center gap-4 px-4 py-3 text-left hover:bg-muted/50 disabled:pointer-events-none">
                <span className={s.tone}>{s.icon}</span>
                <span className="min-w-0"><b className="font-semibold">{g.title}</b> <i className="ml-1 text-sm text-muted-foreground not-italic">{g.text}</i></span>
                <span className="h-2 rounded bg-muted max-sm:hidden"><i className="block h-full rounded" style={{ width: `${(imgs.length / top) * 100}%`, background: s.bar }} /></span>
                <span className="w-8 text-right font-semibold tabular-nums">{imgs.length}</span>
              </button>
              {isOpen && (
                <div className="space-y-2 px-4 pb-4">
                  <div className="flex flex-wrap gap-1.5">
                    {shown.map((im) => (
                      <button key={im.image} type="button" onClick={() => setPick({ group: g.verdict, index: imgs.indexOf(im) })}
                        className="rounded-full border px-3 py-1 text-sm hover:border-primary hover:bg-primary/5">{im.short}</button>
                    ))}
                  </div>
                  {imgs.length > CHIPS && !all.has(g.verdict) && (
                    <button type="button" className="text-sm text-primary hover:underline" onClick={() => setAll((a) => new Set(a).add(g.verdict))}>Show all {imgs.length}</button>
                  )}
                  <p className="text-xs text-muted-foreground">Click an image to see what changed.</p>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      <p className="mt-2 text-sm text-muted-foreground">
        Boxes are matched by overlap: a reviewer's box covering at least {Math.round(b.match_iou * 100)}% of the AI's box (IoU) counts as the same box, so small moves and resizes count as kept.
      </p>
      <ImageDialog domain={domain} exportId={b.export} names={names} index={pick?.index ?? null}
        onIndex={(i) => setPick(i == null || !pick ? null : { group: pick.group, index: i })} />
    </section>
  )
}

function BatchView({ b, domain }: { b: S['BatchDetail']; domain: string }) {
  const parts = [
    { key: 'agreed', label: 'Agreed', count: b.agreed, color: '#3f9a5b' },
    { key: 'corrected', label: 'Corrected', count: b.corrected, color: '#2f5f8f' },
  ].filter((p) => p.count)
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl leading-tight font-bold tracking-tight">Reviews collected on {b.time ? formatDate(b.time, false) : b.export}</h1>
        <p className="mt-1 max-w-3xl text-foreground/80">{b.summary}</p>
      </div>
      {b.notice && <p className="max-w-3xl rounded-lg bg-warn/10 p-3 text-sm text-warn">{b.notice}</p>}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">How often reviewers agreed with the AI</h2>
        <StatusBar parts={parts} />
        {b.reasons.length > 0 && (
          <div className="grid gap-3 md:grid-cols-3">
            {b.reasons.map((r) => (
              <div key={r.key} className="rounded-xl bg-muted/60 p-4">
                <span className="block text-sm text-muted-foreground">{r.title}</span>
                <b className="my-1 block text-xl">{r.corrected} of {r.total} corrected</b>
                <em className="text-[13px] text-muted-foreground not-italic">{r.text}</em>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Who reviewed</h2>
        <div className="grid gap-3 md:grid-cols-3">
          {b.reviewers.map((r) => (
            <div key={r.name} className="flex items-center gap-3 rounded-xl border p-3.5">
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 font-bold text-primary">{r.name.slice(0, 1).toUpperCase()}</span>
              <div className="text-sm">
                <b className="block font-semibold">{r.name}</b>
                <span className="text-[13px] text-muted-foreground">{r.images} images · corrected {r.corrected}, agreed {r.agreed}{r.simulated ? ' · simulated' : ''}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <Groups b={b} domain={domain} />

      <section className="space-y-2 border-t pt-4">
        <h2 className="font-semibold">Keep a record</h2>
        <p className="text-sm text-muted-foreground">Who reviewed each image, when, and what they changed. One row per image.</p>
        <a href={`/api/audit/${domain}/reviews/${b.export}/csv`} download className={buttonVariants()}><Download data-icon="inline-start" /> Download as spreadsheet (CSV)</a>
      </section>
    </div>
  )
}

export function ReviewRecordPage() {
  const app = useApp()
  const { exportId } = useParams()
  const navigate = useNavigate()
  const { search } = useLocation()
  const batches = useBatches(app.domain)
  const list = batches.data
  const current = list?.find((b) => b.export === exportId)?.export ?? list?.[0]?.export
  const detail = useBatchDetail(app.domain, current)

  useEffect(() => {
    if (exportId && list && current && exportId !== current) void navigate({ pathname: `/audit/reviews/${current}`, search }, { replace: true })
  }, [exportId, list, current, search, navigate])

  return (
    <Async query={batches}>
      {(l) => !l.length ? (
        <EmptyState title={`No reviews of ${app.product.label} collected yet`}
          action={<AppLink to="/review/progress" className={buttonVariants({ variant: 'outline' })}>Go to Review progress</AppLink>}>
          Review images in Label Studio, then collect them on the Review progress page.
        </EmptyState>
      ) : (
        <MasterDetail list={<BatchList batches={l} current={current ?? ''} />}>
          <Async query={detail}>{(b) => <BatchView key={b.export} b={b} domain={app.domain} />}</Async>
        </MasterDetail>
      )}
    </Async>
  )
}
