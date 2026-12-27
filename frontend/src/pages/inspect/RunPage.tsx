import { Download, FileText, Send } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2 } from 'lucide-react'
import { useBuildReport, useRun } from '@/api/hooks'
import type { S } from '@/api/client'
import { AppLink } from '@/components/AppLink'
import { InspectionAction, InspectionWorkflow } from '@/components/InspectionWorkflow'
import { JobProgress } from '@/components/JobProgress'
import { Lightbox, type LightboxItem } from '@/components/Lightbox'
import { PageHeader } from '@/components/PageHeader'
import { Paginator, usePagination } from '@/components/Paginator'
import { Segmented } from '@/components/Segmented'
import { StatCard } from '@/components/StatCard'
import { Async } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { formatDate, plural, prettyClass } from '@/lib/format'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 12

function ResultCard({ r, onOpen }: { r: S['RunImage']; onOpen: () => void }) {
  const n = r.detections.length
  const classes = [...new Set(r.detections.map((d) => prettyClass(d.class)))].sort().join(', ')
  return (
    <button type="button" onClick={onOpen} aria-label={`Open ${r.filename}`}
      className="group flex flex-col gap-2 rounded-xl border p-2 text-left transition-shadow hover:shadow-md focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
      {n ? (
        <StatusChip tone="defect" icon={<AlertTriangle className="size-3" />} className="self-start">Defect · {n} · {classes}</StatusChip>
      ) : (
        <StatusChip tone="pass" icon={<CheckCircle2 className="size-3" />} className="self-start">Pass</StatusChip>
      )}
      <img src={r.annotated_url ?? r.image_url ?? ''} alt={r.filename} loading="lazy" className="aspect-square w-full rounded-md bg-muted object-cover" />
      <span className="truncate text-xs text-muted-foreground" title={r.filename}>{r.filename}</span>
    </button>
  )
}

function RunView({ run }: { run: S['RunDetail'] }) {
  const qc = useQueryClient()
  const defect = run.results.filter((r) => r.detections.length)
  const [show, setShow] = useState<'defects' | 'all'>(defect.length ? 'defects' : 'all')
  const [open, setOpen] = useState<number | null>(null)
  const [reportJob, setReportJob] = useState<string | null>(null)
  const build = useBuildReport()

  const shown = show === 'defects'
    ? defect
    : [...run.results].sort((a, b) => b.detections.length - a.detections.length)
  const pager = usePagination(shown, PAGE_SIZE, show)

  const items: LightboxItem[] = shown.map((r) => ({
    title: r.filename,
    src: r.image_url ?? r.annotated_url ?? '',
    width: r.image_url ? r.image_width : null,
    height: r.image_url ? r.image_height : null,
    boxes: r.image_url ? r.detections.map((d) => ({ class: d.class, xyxy: d.bbox_xyxy, confidence: d.confidence })) : [],
    caption: r.detections.length
      ? `${plural(r.detections.length, 'defect')}: ${r.detections.map((d) => `${prettyClass(d.class)} ${d.confidence.toFixed(2)}`).join(', ')}`
      : 'No defects found',
  }))
  const openIndex = (r: S['RunImage']) => shown.indexOf(r)

  return (
    <>
      <InspectionWorkflow step="Inspect" />
      <PageHeader
        title={`Inspection ${formatDate(run.run_time) || run.run}`}
        subtitle={<span className="flex flex-wrap items-center gap-1.5">
          <Badge variant="secondary">{run.product}</Badge>
          <Badge variant="outline">Model {run.model}</Badge>
          <Badge variant="outline">Threshold {run.conf_threshold?.toFixed(2)}</Badge>
          {run.input_folder && <Badge variant="outline">{run.input_folder}</Badge>}
        </span>}
      >
        {run.report_url ? (
          <a href={run.report_url} download className={cn(buttonVariants({ variant: 'outline' }))}><Download data-icon="inline-start" /> Inspection report (PDF)</a>
        ) : (
          <Button variant="outline" disabled={build.isPending || !!reportJob}
            onClick={async () => setReportJob((await build.mutateAsync(run.run)).job_id)}>
            <FileText data-icon="inline-start" /> Build PDF report
          </Button>
        )}
        <Sheet>
          <SheetTrigger render={<Button variant="ghost" />}>Raw JSON</SheetTrigger>
          <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
            <SheetHeader><SheetTitle>Raw results</SheetTitle><SheetDescription>results.json of run {run.run}</SheetDescription></SheetHeader>
            <pre className="px-4 pb-4 text-xs whitespace-pre-wrap">{JSON.stringify(run.results, null, 2)}</pre>
          </SheetContent>
        </Sheet>
      </PageHeader>

      {reportJob && (
        <div className="mb-4"><JobProgress jobId={reportJob} onDone={() => { setReportJob(null); void qc.invalidateQueries({ queryKey: ['run', run.run] }) }} /></div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Images inspected" value={run.images} />
        <StatCard label="Pass" value={run.pass_images} tone="pass" />
        <StatCard label="Defect" value={run.defect_images} tone={run.defect_images ? 'defect' : undefined} hint={`${run.boxes} defect boxes in total`} />
        <StatCard label="Time per image" value={`${run.seconds_per_image.toFixed(2)} s`} />
      </div>

      <div className="my-5">
        <InspectionAction title={run.has_review_queue ? 'Continue this review' : run.defect_images ? 'Choose images for review' : 'No detections above the threshold'}
          actions={<AppLink to={`/review/${run.has_review_queue ? 'progress' : 'queue'}?run=${run.run}&product=${run.domain ?? ''}`}
            className={buttonVariants({ variant: run.defect_images || run.has_review_queue ? 'default' : 'outline' })}>
            <Send data-icon="inline-start" /> {run.has_review_queue ? 'Open inspection review' : run.defect_images ? 'Choose images for review' : 'Choose a spot check'}
          </AppLink>}>
          {run.has_review_queue ? 'See what is waiting in Label Studio and collect reviews that are ready.'
            : run.defect_images ? 'Check which images to send to Label Studio with the AI’s boxes.'
            : 'You can still send an image to Label Studio to check the result.'}
        </InspectionAction>
      </div>
      <Segmented<'defects' | 'all'> value={show} onChange={setShow} options={[{ value: 'defects', label: `Defects (${defect.length})` }, { value: 'all', label: `All images (${run.images})` }]} />

      {!shown.length && (
        <div className="mt-4 flex items-center gap-2 rounded-xl border border-pass/30 bg-pass/5 p-4 text-sm text-pass">
          <CheckCircle2 className="size-4" /> Every image passed: no defects above the confidence threshold.
        </div>
      )}
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
        {pager.slice.map((r) => <ResultCard key={r.filename} r={r} onOpen={() => setOpen(openIndex(r))} />)}
      </div>
      <Paginator page={pager.page} pageCount={pager.pageCount} onPage={pager.setPage} />
      <Lightbox items={items} index={open} onIndexChange={setOpen} />
    </>
  )
}

export function RunPage() {
  const { runId } = useParams()
  const run = useRun(runId)
  return <Async query={run}>{(r) => <RunView key={r.run} run={r} />}</Async>
}
