import { ExternalLink, History, RotateCcw, Send, SlidersHorizontal, TriangleAlert } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { getReviewProgress, useLabelStudio, useQueuePreview, useReviewDefaults, useReviewRuns, useSendQueue } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Hint } from '@/components/Hint'
import { InspectionAction, InspectionWorkflow } from '@/components/InspectionWorkflow'
import { JobProgress } from '@/components/JobProgress'
import { LabelStudioNotice } from '@/components/LabelStudioNotice'
import { Lightbox, type LightboxItem } from '@/components/Lightbox'
import { NativeSelect } from '@/components/NativeSelect'
import { PageHeader } from '@/components/PageHeader'
import { Paginator, usePagination } from '@/components/Paginator'
import { ScriptResult } from '@/components/ScriptResult'
import { StatCard } from '@/components/StatCard'
import { Async, EmptyState, Loading } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Button, buttonVariants } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Slider } from '@/components/ui/slider'
import { formatDate, plural } from '@/lib/format'
import { useDebounced } from '@/lib/useDebounced'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 12
const round2 = (n: number) => Math.round(n * 100) / 100
type SendOutcome = { ok: boolean; log: string; sent: number; skipped: number }
type ReviewHandoff = { tab: Window | null }

function reserveReviewTab() {
  // Opening the tab during the click keeps popup blockers from interrupting the async handoff.
  const tab = window.open('about:blank', '_blank')
  if (tab) {
    tab.opener = null
    tab.document.title = 'Sending to Label Studio'
    tab.document.body.textContent = 'Sending your selected images. The first review will open here.'
  }
  return tab
}

function sendMessage({ sent, skipped }: SendOutcome) {
  if (!sent && skipped) return 'Already in Label Studio. No new task added.'
  if (!sent) return 'No new tasks added.'
  const added = `${plural(sent, 'new task')} added.`
  return skipped ? `${added} ${plural(skipped, 'image')} already in Label Studio.` : added
}

/** Always-send picker: a filter box over the run's file names with tick boxes. */
function ManualPicker({ all, value, onChange }: { all: string[]; value: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState('')
  const shown = all.filter((f) => f.toLowerCase().includes(q.toLowerCase())).slice(0, 60)
  const chosen = new Set(value)
  return (
    <div className="space-y-2">
      <Input aria-label="Filter images" placeholder="Filter images by name…" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul className="max-h-40 space-y-0.5 overflow-y-auto rounded-md border p-1 text-xs">
        {shown.map((f) => (
          <li key={f}>
            <label className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 hover:bg-muted">
              <Checkbox checked={chosen.has(f)}
                onCheckedChange={(c) => onChange(c ? [...value, f] : value.filter((x) => x !== f))} />
              <span className="truncate" title={f}>{f}</span>
            </label>
          </li>
        ))}
        {!shown.length && <li className="p-2 text-muted-foreground">No image matches.</li>}
      </ul>
      {!!value.length && <div className="text-xs text-muted-foreground">{plural(value.length, 'image')} always sent</div>}
    </div>
  )
}

function SentPanel({ run, sent, onAgain, outcome }: { run: string; sent: S['SentStatus']; onAgain: () => void; outcome: SendOutcome | null }) {
  return (
    <div className="space-y-3 rounded-xl border p-4">
      <InspectionAction title="Continue this inspection"
        actions={<AppLink to={`/review/progress?run=${run}`} className={buttonVariants()}>Open inspection review</AppLink>}>
        Open the pending task in Label Studio from there, then return to collect the saved review.
      </InspectionAction>
      <h2 className="flex items-center gap-2 font-semibold"><History className="size-4 text-pass" /> Last send</h2>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <StatusChip tone="pass" icon={<Send className="size-3" />}>Queue: {plural(sent.queued, 'image')} · {formatDate(sent.sent_at)}</StatusChip>
        <span className="text-muted-foreground">→</span>
        {sent.collected
          ? <StatusChip tone="pass">{sent.collected} corrections collected</StatusChip>
          : <StatusChip tone="warn">Corrections not collected yet</StatusChip>}
        {sent.trained_into && <><span className="text-muted-foreground">→</span><StatusChip tone="pass">Used to train {sent.trained_into}</StatusChip></>}
      </div>
      <Hint text="Rebuild the queue and send any images that are new to Label Studio.">
        <Button variant="outline" size="sm" onClick={onAgain}><RotateCcw data-icon="inline-start" /> Send again</Button>
      </Hint>
      {outcome && <ScriptResult ok={outcome.ok} okText={sendMessage(outcome)} failText="Sending failed. See the script output below." log={outcome.log} />}
    </div>
  )
}

function Queue({ run, option, defaults }: { run: string; option: S['RunOption']; defaults: S['ReviewDefaults'] }) {
  const app = useApp()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const handoff = useRef<ReviewHandoff | null>(null)
  useEffect(() => () => {
    handoff.current?.tab?.close()
    handoff.current = null
  }, [])
  const ls = useLabelStudio()
  const [band, setBand] = useState<[number, number]>([defaults.review_min, defaults.accept_min])
  const [spot, setSpot] = useState(Math.round(defaults.spot_check * 100))
  const [seed, setSeed] = useState(defaults.seed)
  const [manual, setManual] = useState<string[]>([])
  const [excluded, setExcluded] = useState<Set<string>>(new Set())
  const [resend, setResend] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [outcome, setOutcome] = useState<SendOutcome | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const send = useSendQueue(app.domain)

  const valid = band[0] < band[1]
  const selection = useMemo<S['QueueParams']>(
    () => ({ review_min: band[0], accept_min: band[1], spot_check: spot / 100, seed, manual }), [band, spot, seed, manual],
  )
  const params = useDebounced(selection)
  const preview = useQueuePreview(app.domain, run, valid ? params : null)
  const p = preview.data
  const queue = p?.queue ?? []
  const toSend = queue.filter((q) => !excluded.has(q.filename))
  const sent = option.sent
  const pager = usePagination(queue, PAGE_SIZE)
  const sendDisabled = !ls.data?.online || !toSend.length || selection !== params || preview.isFetching || !!jobId || send.isPending

  const items: LightboxItem[] = queue.map((q) => ({
    title: q.filename, src: q.annotated_url ?? '', boxes: [],
    caption: `Lowest confidence ${q.min_confidence != null ? q.min_confidence.toFixed(2) : '—'} · ${q.reasons.map((r) => r.replace(/_/g, ' ')).join(', ')}`,
  }))

  function closeReviewTab() {
    handoff.current?.tab?.close()
    handoff.current = null
  }

  async function doSend(openReview = false) {
    if (sendDisabled) return
    setConfirm(false)
    setOutcome(null)
    if (openReview) handoff.current = { tab: reserveReviewTab() }
    try {
      const { job_id } = await send.mutateAsync({
        run, body: { ...selection, excluded: [...excluded] },
      })
      setJobId(job_id)
    } catch (e) {
      closeReviewTab()
      toast.error('Could not send', { description: e instanceof Error ? e.message : String(e) })
    }
  }

  async function openSentReview(pending: ReviewHandoff) {
    const { tab } = pending
    let taskUrl: string | null | undefined
    if (tab && !tab.closed) {
      try {
        taskUrl = (await getReviewProgress(app.domain, run)).next_task_url
      } catch {
        // The inspection page can retry the lookup and provide a regular link to the task.
      }
    }
    if (handoff.current !== pending) return
    handoff.current = null
    if (tab && !tab.closed && taskUrl) {
      tab.location.replace(taskUrl)
    } else {
      tab?.close()
      if (!tab || taskUrl === undefined) toast.info('Open Label Studio from the inspection review page.')
    }
    setJobId(null)
    const next = new URLSearchParams(search)
    next.set('run', run)
    next.set('product', app.domain)
    void navigate({ pathname: '/review/progress', search: next.toString() })
  }

  function sendDone(job: S['Job']) {
    const result = job.status === 'done' ? job.result as SendOutcome : null
    setOutcome(result)
    for (const k of ['review-runs', 'queue-preview', 'review-progress']) void qc.invalidateQueries({ queryKey: [k] })
    if (result?.ok) {
      setResend(false)
      toast.success(sendMessage(result))
      if (handoff.current) {
        void openSentReview(handoff.current)
        return
      }
    }
    closeReviewTab()
    setJobId(null)
  }

  if (sent && !resend && !jobId) return <SentPanel run={run} sent={sent} onAgain={() => setResend(true)} outcome={outcome} />

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card p-3">
        <details className="min-w-0 flex-1">
          <summary className="cursor-pointer text-sm font-medium">Review settings</summary>
          <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <Hint className="shrink-0 text-muted-foreground" text="Boxes in this range send their image to review. Below it: ignored as noise. Above it: trusted.">
            <span className="underline decoration-dotted">Doubtful range</span>
          </Hint>
          <div className="w-36 px-1 sm:w-48">
            <Slider aria-label="Doubtful confidence range" min={0.05} max={1} step={0.05} minStepsBetweenValues={1} value={band}
              onValueChange={(v) => Array.isArray(v) && setBand([round2(v[0]), round2(v[1])])} />
          </div>
          <span className="tabular-nums" data-testid="band-value">{band[0].toFixed(2)} – {band[1].toFixed(2)}</span>
          </div>
        </details>
        <Popover>
          <PopoverTrigger render={<Button variant="outline" size="sm" />}>
            <SlidersHorizontal data-icon="inline-start" /> Add images or spot checks
          </PopoverTrigger>
          <PopoverContent align="end" className="w-[min(24rem,90vw)] space-y-4">
            <div className="space-y-2">
              <div className="flex items-center justify-between text-sm">
                <Hint text="Share of auto-accepted images reviewed anyway, to catch missed defects."><span className="underline decoration-dotted">Random spot check</span></Hint>
                <span className="tabular-nums">{spot}%</span>
              </div>
              <Slider aria-label="Random spot check" min={0} max={30} step={1} value={[spot]}
                onValueChange={(v) => setSpot(Array.isArray(v) ? v[0] : v)} />
            </div>
            <label className="flex items-center justify-between gap-3 text-sm">
              <Hint text="Fixes which images the spot check picks, so the queue is repeatable."><span className="underline decoration-dotted">Random seed</span></Hint>
              <Input type="number" className="w-24" value={seed} onChange={(e) => setSeed(Math.trunc(Number(e.target.value)) || 0)} />
            </label>
            <div className="space-y-1.5 text-sm">
              <div>Always send these images</div>
              <ManualPicker all={p?.filenames ?? []} value={manual} onChange={setManual} />
            </div>
          </PopoverContent>
        </Popover>
      </div>

      {!valid && <div className="rounded-xl border border-defect/30 bg-defect/5 p-3 text-sm text-defect">The lower end of the doubtful range must be below the upper end.</div>}
      {p?.warnings.map((w) => (
        <div key={w} role="status" className="flex items-start gap-2 rounded-xl border border-warn/30 bg-warn/10 p-3 text-sm text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" /> {w}
        </div>
      ))}

      {valid && preview.isPending && <Loading label="Building the queue…" />}
      {preview.isError && <div className="text-sm text-defect">{String(preview.error)}</div>}
      {valid && p && (
        <>
          <div className={cn('grid grid-cols-2 gap-3 lg:grid-cols-4', preview.isPlaceholderData && 'opacity-60')}>
            <StatCard label="Flagged for review" value={`${p.flagged} / ${p.total}`} />
            <StatCard label="Low confidence" value={p.low_confidence} />
            <StatCard label="Spot check" value={p.spot_check} hint={p.manual ? `${p.manual} more flagged by hand` : undefined} />
            <StatCard label="Auto-accepted" value={p.auto_accepted} />
          </div>

          {queue.length > 0 && <InspectionAction title={`${plural(toSend.length, 'image')} selected`} actions={
            <>
              <Button variant="outline" disabled={sendDisabled} onClick={() => setConfirm(true)}>Send only</Button>
              <Hint text={ls.data?.online ? '' : 'Label Studio is unavailable.'}>
                <Button disabled={sendDisabled} onClick={() => void doSend(true)}>
                  <ExternalLink data-icon="inline-start" /> Send &amp; open in Label Studio
                </Button>
              </Hint>
            </>
          }>
            The first review opens in a new tab. Use Send only if someone else will review these images.
          </InspectionAction>}
          {jobId && <JobProgress jobId={jobId} quiet pollInBackground label="Sending to Label Studio…"
            onDone={sendDone} onTrackingError={closeReviewTab} />}
          {outcome && <ScriptResult ok={outcome.ok} okText={sendMessage(outcome)} failText="Sending failed. See the script output below." log={outcome.log} />}

          {queue.length > 0 ? (
            <section>
              <h2 className="mb-2 text-sm">
                <b>Flagged images</b> <span className="text-muted-foreground">· untick any you don't want to send{excluded.size ? ` (${excluded.size} unticked)` : ''}</span>
              </h2>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
                {pager.slice.map((q) => {
                  const idx = queue.indexOf(q)
                  const ticked = !excluded.has(q.filename)
                  return (
                    <div key={q.filename} className={cn('flex flex-col gap-2 rounded-xl border p-2', !ticked && 'opacity-50')}>
                      <button type="button" aria-label={`Open ${q.filename}`} onClick={() => setOpen(idx)} className="rounded-md focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                        {q.annotated_url
                          ? <img src={q.annotated_url} alt={q.filename} loading="lazy" className="aspect-square w-full rounded-md bg-muted object-cover" />
                          : <div className="grid aspect-square w-full place-items-center rounded-md bg-muted text-xs text-muted-foreground">Image not found</div>}
                      </button>
                      <label className="flex cursor-pointer items-center gap-2 text-xs" title={q.filename}>
                        <Checkbox checked={ticked}
                          onCheckedChange={(c) => setExcluded((s) => { const n = new Set(s); if (c) n.delete(q.filename); else n.add(q.filename); return n })} />
                        <span className="truncate">{q.filename.slice(0, 22)} · min {q.min_confidence != null ? q.min_confidence.toFixed(2) : '—'}</span>
                      </label>
                      <span className="text-xs text-muted-foreground">{q.reasons.map((r) => r.replace(/_/g, ' ')).join(', ')}</span>
                    </div>
                  )
                })}
              </div>
              <Paginator page={pager.page} pageCount={pager.pageCount} onPage={pager.setPage} />
              <Lightbox items={items} index={open} onIndexChange={setOpen} />
            </section>
          ) : (
            <EmptyState title="No images selected for review"
              action={<AppLink to={`/inspect/runs/${run}`} className={buttonVariants({ variant: 'outline' })}>Back to results</AppLink>}>
              You can leave this inspection as it is, or choose images using Add images or spot checks.
            </EmptyState>
          )}
        </>
      )}

      <ConfirmDialog open={confirm} onOpenChange={setConfirm}
        title={`Send ${plural(toSend.length, 'image')} to Label Studio?`}
        description={sent
          ? 'Images already in Label Studio will be skipped.'
          : `They appear in the ${app.product.ls_title} project with the model's boxes pre-drawn, ready for a reviewer.`}
        confirmLabel="Send" onConfirm={() => void doSend()} />
    </div>
  )
}

export function ReviewQueuePage() {
  const app = useApp()
  const [sp, setSp] = useSearchParams()
  const runs = useReviewRuns(app.domain)
  const defaults = useReviewDefaults()
  const list = runs.data ?? []
  const wanted = sp.get('run')
  const option = list.find((r) => r.run === wanted) ?? list[0]

  return (
    <>
      <InspectionWorkflow step="Choose images" />
      <PageHeader title="Review queue" subtitle="Check the suggested images, add any others you want reviewed, then send them to Label Studio." />
      <LabelStudioNotice doing="sent" />
      <Async query={runs}>
        {() => !option ? (
          <EmptyState title={`No ${app.product.label} inspection runs yet`}
            action={<AppLink to="/inspect" className={buttonVariants({ variant: 'outline' })}>Go to Inspect</AppLink>}>
            Start an inspection to choose images for review.
          </EmptyState>
        ) : (
          <div className="space-y-4">
            <label className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted-foreground">Inspection run</span>
              <NativeSelect aria-label="Inspection run" className="max-w-full" value={option.run}
                onChange={(e) => setSp((prev) => { const n = new URLSearchParams(prev); n.set('run', e.target.value); return n }, { replace: true })}>
                {list.map((r) => (
                  <option key={r.run} value={r.run}>
                    {formatDate(r.run_time) || r.run} · {r.input_folder} · {plural(r.images, 'image')}
                  </option>
                ))}
              </NativeSelect>
              {option.sent && <StatusChip tone="pass">sent</StatusChip>}
              <AppLink to={`/inspect/runs/${option.run}`} className="text-primary underline decoration-dotted">View results</AppLink>
            </label>
            {defaults.data
              ? <Queue key={option.run} run={option.run} option={option} defaults={defaults.data} />
              : <Loading />}
          </div>
        )}
      </Async>
    </>
  )
}
