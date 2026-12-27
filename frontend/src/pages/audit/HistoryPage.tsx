import { ArrowRight, Ban, Bot, Check, Clock, Code, Download, Minus, Pencil } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate, useLocation, useParams } from 'react-router'
import { useHistoryDetail, useHistoryList } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { Lightbox, type LightboxItem } from '@/components/Lightbox'
import { MasterDetail } from '@/components/MasterDetail'
import { Paginator, usePagination } from '@/components/Paginator'
import { StatusBar, type BarSegment } from '@/components/StatusBar'
import { Async, EmptyState } from '@/components/States'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { formatDate } from '@/lib/format'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 10
const ORDER = ['waiting', 'corrected', 'agreed', 'confident', 'unchecked', 'none', 'excluded']
const COLOR: Record<string, string> = {
  waiting: '#e0a040', corrected: '#2f5f8f', agreed: '#3f9a5b', confident: '#8fb3dd', unchecked: '#8fb3dd', none: '#c8ccd4', excluded: '#9a9ea8',
}
const ICON: Record<string, { icon: ReactNode; tone: string }> = {
  waiting: { icon: <Clock className="size-4" />, tone: 'text-warn' },
  corrected: { icon: <Pencil className="size-4" />, tone: 'text-primary' },
  agreed: { icon: <Check className="size-4" />, tone: 'text-pass' },
  confident: { icon: <Bot className="size-4" />, tone: 'text-muted-foreground' },
  unchecked: { icon: <Bot className="size-4" />, tone: 'text-primary' },
  none: { icon: <Minus className="size-4" />, tone: 'text-muted-foreground' },
  excluded: { icon: <Ban className="size-4" />, tone: 'text-muted-foreground' },
}
const STATE_TONE: Record<string, string> = { green: 'text-pass', orange: 'text-warn', gray: 'text-muted-foreground' }

function RunList({ runs, current }: { runs: S['HistoryListItem'][]; current: string }) {
  return (
    <ul className="space-y-2" aria-label="Inspections">
      {runs.map((r) => (
        <li key={r.run}>
          <AppLink to={`/audit/history/${r.run}`} aria-current={r.run === current ? 'true' : undefined}
            className={cn('block rounded-lg border p-3 transition-colors hover:border-primary', r.run === current && 'border-primary bg-primary/5')}>
            <b className="text-[15px]">{formatDate(r.run_time, false) || r.run}</b>
            <span className="block text-[13px] text-muted-foreground">
              {r.run_time ? formatDate(r.run_time).split(', ')[1] : ''} · {r.images} images{r.input_folder ? ` · ${r.input_folder}` : ''}
            </span>
            <span className={cn('mt-1 block text-[13px] font-semibold', STATE_TONE[r.tone])}>{r.state}</span>
          </AppLink>
        </li>
      ))}
    </ul>
  )
}

function Technical({ t }: { t: S['Technical'] }) {
  const top = Math.max(1, ...t.classes.map((c) => c.count))
  return (
    <Collapsible>
      <CollapsibleTrigger className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline">
        <Code className="size-4" /> Technical details <span className="text-muted-foreground">· for CV engineers</span>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-3 space-y-4 rounded-xl border p-4">
        <dl className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
          {t.fields.map((f) => (
            <div key={f.label}><dt className="text-xs text-muted-foreground">{f.label}</dt><dd><code className="text-[13px]">{f.value}</code></dd></div>
          ))}
        </dl>
        <dl className="grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-2">
          {t.tiles.map((f) => (
            <div key={f.label} className="rounded-lg bg-muted/60 px-3 py-2"><dt className="text-xs text-muted-foreground">{f.label}</dt><dd className="text-lg font-semibold">{f.value}</dd></div>
          ))}
        </dl>
        {t.classes.length > 0 && (
          <div>
            <div className="text-xs text-muted-foreground">Boxes per class</div>
            <ul className="mt-2 grid gap-x-7 gap-y-1.5 font-mono text-[13px] md:grid-cols-2">
              {t.classes.map((c) => (
                <li key={c.name} className="grid grid-cols-[130px_1fr_32px] items-center gap-2.5">
                  <span>{c.name}</span>
                  <span className="h-1.5 rounded bg-muted"><i className="block h-full rounded bg-[#2a78d6]" style={{ width: `${(c.count / top) * 100}%` }} /></span>
                  <b className="text-right font-normal">{c.count}</b>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-xs text-muted-foreground">{t.rule}</p>
      </CollapsibleContent>
    </Collapsible>
  )
}

function Detail({ run, accept }: { run: S['HistoryImage']; accept: number }) {
  return (
    <div className="space-y-2 text-sm">
      <p>{run.reason}</p>
      {run.boxes.length > 0 && (
        <table className="font-mono text-[13px]">
          <thead className="text-left text-muted-foreground"><tr><th className="pr-5 font-normal">box</th><th className="pr-5 font-normal">class</th><th className="pr-5 font-normal">conf</th><th className="font-normal">xyxy px{run.image_width ? ` (${run.image_width}×${run.image_height})` : ''}</th></tr></thead>
          <tbody>
            {run.boxes.map((b) => (
              <tr key={b.box}>
                <td className="pr-5">{b.box}</td><td className="pr-5">{b.class}</td>
                <td className={cn('pr-5', b.confidence < accept && 'text-warn')}>{b.confidence.toFixed(4)}</td>
                <td>{b.xyxy.map((v) => Math.round(v)).join(', ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {run.processing_time_s != null && <p className="text-xs text-muted-foreground">Processed in {run.processing_time_s.toFixed(3)} s</p>}
    </div>
  )
}

function RunDetail({ d, domain }: { d: S['HistoryDetail']; domain: string }) {
  const [filter, setFilter] = useState<string | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const rows = [...d.rows].sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || a.image.localeCompare(b.image))
  const shown = filter ? rows.filter((r) => r.status === filter) : rows
  const pager = usePagination(shown, PAGE_SIZE, filter)
  const parts: BarSegment[] = d.bar.map((b) => ({ key: b.status, label: b.label, count: b.count, color: COLOR[b.status] ?? '#999' }))

  const items: LightboxItem[] = shown.map((r) => ({
    title: r.image,
    src: r.image_url ?? r.annotated_url ?? '',
    width: r.image_url ? r.image_width : null,
    height: r.image_url ? r.image_height : null,
    boxes: r.image_url ? r.boxes.map((b) => ({ class: b.class, xyxy: b.xyxy, confidence: b.confidence })) : [],
    caption: <Detail run={r} accept={d.accept_min} />,
  }))
  const when = d.run_time ? formatDate(d.run_time) : d.run

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-3xl leading-tight font-bold tracking-tight">Inspection on {when}</h1>
        <p className="mt-1 max-w-3xl text-foreground/80">{d.summary}</p>
      </div>
      {d.early && (
        <p className="max-w-3xl rounded-lg bg-warn/10 p-3 text-sm text-warn">
          This is an early inspection. The system did not yet decide which images needed a person to check, so nothing here was sent for review.
        </p>
      )}
      <StatusBar parts={parts} active={filter} onSelect={setFilter} />
      {d.waiting > 0 && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          Reviews done in Label Studio count once they are collected for this inspection.
          <AppLink to={`/review/progress?run=${d.run}`} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">Open inspection review <ArrowRight className="size-3.5" /></AppLink>
        </p>
      )}
      <Technical t={d.technical} />

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">
          {filter ? `${parts.find((p) => p.key === filter)?.label} (${shown.length} of ${rows.length})` : `All images (${rows.length})`}
        </h2>
        <ul className="divide-y rounded-xl border">
          {pager.slice.map((r) => {
            const i = ICON[r.status] ?? ICON.none
            return (
              <li key={r.image}>
                <button type="button" onClick={() => setOpen(shown.indexOf(r))} aria-label={`Open ${r.image}`}
                  className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none">
                  <span className={i.tone}>{i.icon}</span>
                  <span className="font-medium">{r.title}</span>
                  {r.spot_check && <Badge variant="secondary">Spot check</Badge>}
                  <span className="hidden min-w-0 flex-1 truncate text-xs text-muted-foreground md:block" title={r.image}>{r.image}</span>
                  <em className={cn('ml-auto font-semibold not-italic', i.tone)}>{r.status_label}</em>
                </button>
              </li>
            )
          })}
        </ul>
        <Paginator page={pager.page} pageCount={pager.pageCount} onPage={pager.setPage} />
      </section>
      <Lightbox items={items} index={open} onIndexChange={setOpen} />

      <section className="space-y-2 border-t pt-4">
        <h2 className="font-semibold">Keep a record</h2>
        <p className="text-sm text-muted-foreground">Downloads every defect found in this inspection, one row per defect.</p>
        <div className="flex flex-wrap items-center gap-3">
          <a href={`/api/audit/${domain}/history/${d.run}/csv`} download className={buttonVariants()}><Download data-icon="inline-start" /> Download as spreadsheet (CSV)</a>
          <a href={`/api/audit/${domain}/history/${d.run}/boxes.json`} download className="text-sm text-primary hover:underline">Box positions for developers (JSON)</a>
        </div>
      </section>
    </div>
  )
}

export function HistoryPage() {
  const app = useApp()
  const { runId } = useParams()
  const runs = useHistoryList(app.domain)
  const list = runs.data ?? []
  const current = list.find((r) => r.run === runId)?.run ?? list[0]?.run
  const detail = useHistoryDetail(app.domain, current)
  useNavigateToValid(runId, runs.data, current)

  return (
    <Async query={runs}>
      {(l) => !l.length ? (
        <EmptyState title={`No inspections of ${app.product.label} yet`}
          action={<AppLink to="/inspect" className={buttonVariants({ variant: 'outline' })}>Go to Inspect</AppLink>}>
          Run one on the Inspect page and it shows up here.
        </EmptyState>
      ) : (
        <MasterDetail list={<RunList runs={l} current={current ?? ''} />}>
          <Async query={detail}>{(d) => <RunDetail key={d.run} d={d} domain={app.domain} />}</Async>
        </MasterDetail>
      )}
    </Async>
  )
}

/** A stale link (another product's run, a deleted run) falls back to the latest one instead of an error. */
function useNavigateToValid(runId: string | undefined, list: unknown[] | undefined, current: string | undefined) {
  const navigate = useNavigate()
  const { search } = useLocation()
  useEffect(() => {
    if (runId && list && current && runId !== current) void navigate({ pathname: `/audit/history/${current}`, search }, { replace: true })
  }, [runId, list, current, search, navigate])
}
