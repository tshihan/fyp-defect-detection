import { Check, Download, ExternalLink, Pencil, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useCollect, useCorrections, useReviewProgress, useRun } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { Hint } from '@/components/Hint'
import { ImageWithBoxes } from '@/components/ImageWithBoxes'
import { InspectionAction, InspectionWorkflow } from '@/components/InspectionWorkflow'
import { JobProgress } from '@/components/JobProgress'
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
import { ReviewInbox } from './ReviewInbox'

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
  const [search] = useSearchParams()
  const { domain } = useApp()
  const run = search.get('run') || undefined
  return run ? <ReviewProgressView key={`${domain}:${run}`} domain={domain} run={run} /> : <ReviewInbox />
}

export function ProjectReviewPage() {
  const { domain } = useApp()
  return <ReviewProgressView key={domain} domain={domain} />
}

function ReviewProgressView({ domain, run }: { domain: string; run?: string }) {
  const qc = useQueryClient()
  const inspection = useRun(run)
  const progress = useReviewProgress(domain, run)
  const corrections = useCorrections(domain, run)
  const collect = useCollect(domain, run)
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

  const details = inspection.data
  const queuePath = run ? `/review/queue?run=${run}` : '/review/queue'
  const refresh = <Button variant="outline" onClick={() => void progress.refetch()} disabled={progress.isFetching}>
    <RefreshCw data-icon="inline-start" /> Refresh status
  </Button>

  return (
    <>
      {run && <InspectionWorkflow step="Review & collect" />}
      <PageHeader title={run ? "Inspection review" : "Project-wide reviews"} subtitle={run
        ? `Inspection ${formatDate(details?.run_time) || run}${details?.input_folder ? ` · ${details.input_folder}` : ''}`
        : 'Track the Label Studio reviews for this product and collect saved corrections.'}>
        {run && <AppLink to={`/inspect/runs/${run}`} className={buttonVariants({ variant: 'outline' })}>Inspection results</AppLink>}
        <AppLink to="/review/progress" className={buttonVariants({ variant: 'ghost' })}>Back to review inbox</AppLink>
      </PageHeader>
      <Async query={progress}>
        {(p) => {
          if (!p.online) return <InspectionAction title="Review status is unavailable" actions={refresh}>
            Check that Label Studio is running and that the app can access the review project.
          </InspectionAction>
          if (!p.project_found) return <EmptyState title={`Review project “${p.project_title}” is missing`}>
            Ask the person who manages this system to set up the Label Studio project.
          </EmptyState>
          if (!p.queued) return <InspectionAction title={run && details?.has_review_queue
            ? 'No tasks linked to this inspection' : 'No images have been sent for review'}
            actions={<AppLink to={run && details?.has_review_queue ? '/review/progress' : queuePath} className={buttonVariants()}>
              {run && details?.has_review_queue ? 'Open review inbox' : 'Open review queue'}
            </AppLink>}>
            {run && details?.has_review_queue
              ? 'If these images already went to Label Studio, you can find their original inspection in the inbox.'
              : 'Choose images in the review queue to send them to Label Studio.'}
          </InspectionAction>

          const waiting = p.remaining > 0
          const ready = p.not_collected > 0
          const busy = !!jobId || collect.isPending
          return (
            <div className="space-y-4">
              <InspectionAction title={ready ? 'Corrections ready to collect' : waiting ? 'Continue reviewing in Label Studio' : 'Review complete'}
                actions={
                  <>
                    {(waiting || p.project_url) && <a href={p.next_task_url ?? p.project_url ?? undefined} target="_blank" rel="noreferrer"
                      className={buttonVariants({ variant: waiting && !ready ? 'default' : 'outline' })}>
                      <ExternalLink data-icon="inline-start" /> {waiting ? 'Open next review in Label Studio' : 'Open Label Studio project'}
                    </a>}
                    {ready && <Button onClick={start} disabled={busy}>
                      <Download data-icon="inline-start" /> Collect {plural(p.not_collected, 'new correction')}{!run && ' across this project'}
                    </Button>}
                    {waiting && refresh}
                  </>
                }>
                {ready
                  ? `Collect the saved reviews${run ? ' for this inspection' : ''}. ${waiting ? 'You can return to Label Studio for the remaining images.' : 'The results will appear below.'}`
                  : waiting ? 'Save your review in the new tab, then return here. The status updates automatically.'
                    : p.already_collected ? 'All saved reviews have been collected.' : 'All review tasks were skipped. There are no corrections to collect.'}
              </InspectionAction>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <StatCard label="Awaiting review" value={p.remaining} />
                <StatCard label="Ready to collect" value={p.not_collected} />
                <StatCard label="Collected" value={p.already_collected} />
                <StatCard label="Skipped" value={p.skipped} />
              </div>
              <div className="flex items-center gap-3 text-sm text-muted-foreground">
                <span>{p.reviewed + p.skipped} of {p.queued} review tasks resolved</span>
                <Progress aria-label="Review progress" className="max-w-60 flex-1" value={Math.round(((p.reviewed + p.skipped) / p.queued) * 100)} />
              </div>
              {jobId && <JobProgress jobId={jobId} quiet label="Collecting corrections…" onDone={done} />}
              {outcome && <ScriptResult ok={outcome.ok} okText="Corrections collected." failText="Collecting failed. See the details below." log={outcome.log} />}
            </div>
          )
        }}
      </Async>
      {corrections.data && <LatestCorrections key={corrections.data.export} c={corrections.data} />}
    </>
  )
}
