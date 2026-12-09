import { Check, Download, ExternalLink, Pencil } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useCollect, useCorrections, useLabelStudio, useReviewProgress } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { Hint } from '@/components/Hint'
import { ImageWithBoxes } from '@/components/ImageWithBoxes'
import { JobProgress } from '@/components/JobProgress'
import { LabelStudioNotice } from '@/components/LabelStudioNotice'
import { PageHeader } from '@/components/PageHeader'
import { Paginator, usePagination } from '@/components/Paginator'
import { ScriptResult } from '@/components/ScriptResult'
import { Segmented } from '@/components/Segmented'
import { StatCard } from '@/components/StatCard'
import { Async, EmptyState } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Button, buttonVariants } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { formatDate, plural } from '@/lib/format'

const CARD_PAGE = 8
const ROW_PAGE = 20
type Filter = 'all' | 'corrected' | 'accepted'
type View = 'cards' | 'table'

function CorrectionCard({ m }: { m: S['CorrectionItem'] }) {
  return (
    <div className="space-y-2 rounded-xl border p-3">
      <div className="grid grid-cols-2 gap-2">
        <figure className="space-y-1">
          {m.before_url
            ? <img src={m.before_url} alt={`Model output for ${m.filename}`} loading="lazy" className="aspect-square w-full rounded-md bg-muted object-cover" />
            : <div className="grid aspect-square place-items-center rounded-md bg-muted text-xs text-muted-foreground">Model output not found</div>}
          <figcaption className="text-xs text-muted-foreground">Model · {plural(m.predicted_boxes, 'box', 'boxes')}</figcaption>
        </figure>
        <figure className="space-y-1">
          {m.after_url
            ? <ImageWithBoxes src={m.after_url} width={m.after_width} height={m.after_height} boxes={m.after_boxes}
                alt={`Reviewer boxes for ${m.filename}`} showLabels={false} className="block w-full" imgClassName="aspect-square w-full rounded-md bg-muted object-cover" />
            : <div className="grid aspect-square place-items-center rounded-md bg-muted text-xs text-muted-foreground">Image not found</div>}
          <figcaption className="text-xs text-muted-foreground">Reviewer · {plural(m.final_boxes, 'box', 'boxes')}</figcaption>
        </figure>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {m.unchanged
          ? <StatusChip tone="pass" icon={<Check className="size-3" />}>Accepted as-is</StatusChip>
          : <StatusChip tone="warn" icon={<Pencil className="size-3" />}>Corrected</StatusChip>}
        <span className="text-muted-foreground">
          {m.unchanged ? `${plural(m.predicted_boxes, 'box', 'boxes')} confirmed` : `${m.predicted_boxes} → ${plural(m.final_boxes, 'box', 'boxes')} · kept ${m.boxes_kept} of ${m.predicted_boxes}`}
        </span>
      </div>
      <div className="text-xs text-muted-foreground">
        <Hint text={m.filename}><b className="text-foreground">{m.short_name}</b></Hint> · {m.reasons || 'no reason recorded'}
      </div>
    </div>
  )
}

function CorrectionTable({ rows }: { rows: S['CorrectionItem'][] }) {
  const pager = usePagination(rows, ROW_PAGE)
  return (
    <>
      <div className="overflow-x-auto rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              {['Image', 'Reviewer', 'Reviewed at', 'Model boxes', 'Final boxes', 'Kept', 'Removed / changed', 'Added / changed', 'Reasons'].map((h) => <TableHead key={h}>{h}</TableHead>)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {pager.slice.map((m) => (
              <TableRow key={m.filename}>
                <TableCell className="max-w-48 truncate" title={m.filename}>{m.filename}</TableCell>
                <TableCell>{m.reviewer}</TableCell>
                <TableCell className="whitespace-nowrap">{formatDate(m.reviewed_at)}</TableCell>
                <TableCell className="tabular-nums">{m.predicted_boxes}</TableCell>
                <TableCell className="tabular-nums">{m.final_boxes}</TableCell>
                <TableCell className="tabular-nums">{m.boxes_kept}</TableCell>
                <TableCell className="tabular-nums">{m.boxes_removed_or_changed}</TableCell>
                <TableCell className="tabular-nums">{m.boxes_added_or_changed}</TableCell>
                <TableCell>{m.reasons}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <Paginator page={pager.page} pageCount={pager.pageCount} onPage={pager.setPage} />
    </>
  )
}

function LatestCorrections({ c }: { c: S['Corrections'] }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [view, setView] = useState<View>('cards')
  const rows = c.items.filter((m) => filter === 'all' || (filter === 'corrected') === !m.unchanged)
  const pager = usePagination(rows, CARD_PAGE, filter)
  const names = filter === 'accepted' ? 'accepted as-is' : filter

  return (
    <section className="mt-8 space-y-4 border-t pt-6">
      <div>
        <h2 className="text-lg font-semibold">Latest corrections</h2>
        <p className="text-sm text-muted-foreground">
          Collected {c.collected_at ? formatDate(c.collected_at) : c.export} · reviewed by {c.reviewers.join(', ') || 'unknown'} · <code className="text-xs">{c.path}</code>
        </p>
      </div>
      {!c.items.length ? (
        <p className="text-sm text-muted-foreground">No reviewed images in this export.</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard label="Images reviewed" value={c.reviewed} />
            <StatCard label="Corrected" value={c.corrected} />
            <StatCard label="Accepted as-is" value={c.accepted} />
            <StatCard label="Boxes (model → final)" value={`${c.boxes_model} → ${c.boxes_final}`}
              hint="Total boxes the model drew vs. total boxes after review, across all images." />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Segmented<Filter> value={filter} onChange={setFilter}
              options={[{ value: 'all', label: 'All' }, { value: 'corrected', label: 'Corrected' }, { value: 'accepted', label: 'Accepted as-is' }]} />
            <Segmented<View> value={view} onChange={setView} options={[{ value: 'cards', label: 'Cards' }, { value: 'table', label: 'Table' }]} />
          </div>
          {!rows.length ? <p className="text-sm text-muted-foreground">No {names} images in this export.</p>
            : view === 'table' ? <CorrectionTable key={filter} rows={rows} />
            : (
              <>
                <div className="grid gap-3 md:grid-cols-2">{pager.slice.map((m) => <CorrectionCard key={m.filename} m={m} />)}</div>
                <Paginator page={pager.page} pageCount={pager.pageCount} onPage={pager.setPage} />
              </>
            )}
        </>
      )}
    </section>
  )
}

export function ReviewProgressPage() {
  const app = useApp()
  const qc = useQueryClient()
  const ls = useLabelStudio()
  const progress = useReviewProgress(app.domain)
  const corrections = useCorrections(app.domain)
  const collect = useCollect(app.domain)
  const [jobId, setJobId] = useState<string | null>(null)
  const [outcome, setOutcome] = useState<{ ok: boolean; log: string } | null>(null)

  async function start() {
    setOutcome(null)
    try {
      setJobId((await collect.mutateAsync()).job_id)
    } catch (e) {
      toast.error('Could not collect', { description: e instanceof Error ? e.message : String(e) })
    }
  }

  function done(job: S['Job']) {
    setJobId(null)
    if (job.status === 'done') setOutcome(job.result as { ok: boolean; log: string })
    for (const k of ['review-progress', 'corrections', 'readiness', 'review-runs']) void qc.invalidateQueries({ queryKey: [k] })
  }

  const p = progress.data
  const lsUrl = ls.data?.url ?? 'http://localhost:8080'

  return (
    <>
      <PageHeader title="Review progress"
        subtitle={<>How many flagged images have been reviewed in Label Studio. Collect the submitted corrections to turn them into training data in <code>data/corrections/</code>.</>} />
      <LabelStudioNotice doing="collected" />
      <Async query={progress}>
        {() => p && p.online && !p.project_found ? (
          <EmptyState title={`Project “${p.project_title}” not found`}>
            Create it with <code>.venv-labelstudio/bin/python -m backend.review.setup_labelstudio_projects</code>.
          </EmptyState>
        ) : p && p.online ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="In review queue" value={p.queued} />
              <StatCard label="Reviewed" value={p.reviewed} />
              <StatCard label="Skipped" value={p.skipped} />
              <StatCard label="Remaining" value={p.remaining} />
            </div>
            {p.queued > 0 && <Progress aria-label="Review progress" value={Math.round(((p.reviewed + p.skipped) / p.queued) * 100)} />}
            <div className="flex flex-wrap items-center gap-3">
              <Hint text={p.not_collected ? '' : 'Every reviewed image is already collected. Review more images in Label Studio first.'}>
                <Button size="lg" className="h-10 px-4 text-base" disabled={!p.not_collected || !!jobId || collect.isPending} onClick={start}>
                  <Download data-icon="inline-start" /> Collect {plural(p.not_collected, 'new correction')}
                </Button>
              </Hint>
              <a href={lsUrl} target="_blank" rel="noreferrer" className={buttonVariants({ variant: 'outline' })}>
                <ExternalLink data-icon="inline-start" /> Open Label Studio
              </a>
              {p.reviewed > p.not_collected && (
                <span className="text-sm text-muted-foreground">{p.reviewed - p.not_collected} reviewed image(s) already collected into <code>data/corrections/</code>.</span>
              )}
            </div>
            {jobId && <JobProgress jobId={jobId} quiet label="Collecting corrections…" onDone={done} />}
            {outcome && <ScriptResult ok={outcome.ok} okText="Corrections collected." failText="Collecting failed. See the script output below." log={outcome.log} />}
          </div>
        ) : null}
      </Async>
      {corrections.data && <LatestCorrections key={corrections.data.export} c={corrections.data} />}
    </>
  )
}
