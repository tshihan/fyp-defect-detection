import { ArrowRight, Check, CircleMinus, FlaskConical, Hourglass, ShieldCheck, Square, X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useReadiness, useRetrainActions, useRetrainHistory, useRetrainJob } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Hint } from '@/components/Hint'
import { PageHeader } from '@/components/PageHeader'
import { Async, EmptyState } from '@/components/States'
import { Button, buttonVariants } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { formatDate, plural } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Status icon from the backend's readiness / safety-check lists. Green and red only ever mean pass / defect. */
function StatusIcon({ icon }: { icon: string }) {
  const base = 'mt-0.5 grid size-5 shrink-0 place-items-center rounded-full'
  if (icon === 'check_circle') return <span className={cn(base, 'bg-pass text-white')}><Check className="size-3.5" strokeWidth={3} /></span>
  if (icon === 'cancel') return <span className={cn(base, 'bg-defect text-white')}><X className="size-3.5" strokeWidth={3} /></span>
  if (icon === 'warning') return <span className={cn(base, 'bg-warn text-white')}><span className="text-xs font-bold">!</span></span>
  return <span className={cn(base, 'border-2 border-muted-foreground/50')} />
}

function CheckRow({ icon, title, detail, children }: { icon: string; title: string; detail: string; children?: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <StatusIcon icon={icon} />
      <div className="min-w-0 text-sm">
        <div className="font-medium">{title}</div>
        <div className="text-muted-foreground">{detail}</div>
        {children}
      </div>
    </li>
  )
}

function ModelInUse({ model }: { model: S['ModelInUse'] }) {
  return (
    <div className="mb-6">
      <div className="text-3xl font-bold tracking-tight">Model {model.version} in use</div>
      <p className="mt-1 text-muted-foreground">{model.line}</p>
      <AppLink to="/audit/quality" className="mt-2 inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">
        <ShieldCheck className="size-4" /> How good is it? See Audit → AI quality
      </AppLink>
    </div>
  )
}

function ReadyCard({ domain }: { domain: string }) {
  const [epochs, setEpochs] = useState(30)
  const readiness = useReadiness(domain, epochs)
  const { start } = useRetrainActions()
  const [confirm, setConfirm] = useState<'retrain' | 'control' | null>(null)

  async function go(kind: 'retrain' | 'control') {
    setConfirm(null)
    try {
      await start.mutateAsync({ domain, kind, epochs })
      toast.success(kind === 'retrain' ? 'Retrain started' : 'Comparison run started')
    } catch (e) {
      toast.error('Could not start training', { description: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <Async query={readiness}>
      {(r) => {
        const buttons = {
          review: { label: 'Go to Review queue', disabled: false, hint: '' },
          retrain: { label: 'Retrain model', disabled: !r.can_retrain, hint: r.can_retrain ? `Trains on all ${r.corrections_used} correction(s), ${r.new_corrections} of which are new.` : r.retrain_hint },
          compare: { label: 'Run comparison', disabled: !r.can_compare, hint: r.compare_hint },
        } as const
        const order = [r.step, ...(['review', 'retrain', 'compare'] as const).filter((n) => n !== r.step)]
        const leftOut = Object.entries(r.left_out).filter(([, files]) => files.length)
        return (
          <section className="mb-8">
            <h2 className="mb-3 text-lg font-semibold">Ready to retrain?</h2>
            <div className="grid gap-6 rounded-xl border p-5 md:grid-cols-[1.5fr_1fr]">
              <div className="space-y-4">
                <h3 className="font-semibold">{r.title}</h3>
                <ul className="space-y-3">
                  {r.items.map((it, i) => (
                    <CheckRow key={it.title} {...it}>
                      {i === 0 && r.step === 'review' && r.pool_size > 0 && (
                        <AppLink to="/review/progress" className="mt-1 inline-flex items-center gap-1 font-medium text-primary hover:underline">
                          Collect corrections <ArrowRight className="size-3.5" />
                        </AppLink>
                      )}
                    </CheckRow>
                  ))}
                </ul>
                {leftOut.length > 0 && (
                  <Collapsible>
                    <CollapsibleTrigger className="text-sm text-primary underline decoration-dotted">Left-out corrections</CollapsibleTrigger>
                    <CollapsibleContent className="mt-2 space-y-1 text-sm">
                      {leftOut.map(([split, files]) => (
                        <div key={split}><b>{split.replace(/_/g, ' ')}:</b> {files.map((f) => <code key={f} className="mr-1.5 text-xs">{f}</code>)}</div>
                      ))}
                    </CollapsibleContent>
                  </Collapsible>
                )}
              </div>
              <div className="flex flex-col justify-center gap-2">
                {order.map((name) => {
                  const b = buttons[name]
                  const primary = name === r.step
                  if (name === 'review') {
                    return <AppLink key={name} to="/review/queue" className={cn(buttonVariants({ variant: primary ? 'default' : 'outline', size: 'lg' }), 'h-10 w-full')}>{b.label}</AppLink>
                  }
                  const kind = name === 'retrain' ? 'retrain' : 'control'
                  return (
                    <Hint key={name} text={b.hint} className="block">
                      <Button variant={primary ? 'default' : 'outline'} size="lg" className="h-10 w-full" disabled={b.disabled || start.isPending}
                        onClick={() => setConfirm(kind)}>
                        {name === 'compare' && <FlaskConical data-icon="inline-start" />}{b.label}
                      </Button>
                    </Hint>
                  )
                })}
                <p className="text-center text-xs text-muted-foreground">{r.note}</p>
                <Collapsible>
                  <CollapsibleTrigger className="mx-auto block text-xs text-primary underline decoration-dotted">Advanced</CollapsibleTrigger>
                  <CollapsibleContent className="mt-2">
                    <label className="flex items-center justify-between gap-3 text-sm">
                      <Hint text="Used by both the retrain and the comparison run."><span className="underline decoration-dotted">Epochs</span></Hint>
                      <Input type="number" min={1} max={300} step={5} className="w-24" value={epochs}
                        onChange={(e) => setEpochs(Math.min(300, Math.max(1, Math.trunc(Number(e.target.value)) || 1)))} />
                    </label>
                  </CollapsibleContent>
                </Collapsible>
              </div>
            </div>
            <ConfirmDialog open={confirm !== null} onOpenChange={(o) => !o && setConfirm(null)}
              title={confirm === 'retrain' ? 'Retrain the model?' : 'Run a comparison?'}
              description={confirm === 'retrain'
                ? `Trains for ${epochs} epochs on all corrections. It runs in the background and can take a while; inspection stays available but may be slower. The new model is only put into use if it passes every safety check.`
                : `Runs the same ${epochs}-epoch training without corrections, to measure what extra training alone does. It is never put into use.`}
              confirmLabel={confirm === 'retrain' ? 'Retrain' : 'Run comparison'} onConfirm={() => confirm && void go(confirm)} />
          </section>
        )
      }}
    </Async>
  )
}

function LogBox({ log, open }: { log?: string | null; open?: boolean }) {
  return (
    <Collapsible defaultOpen={open}>
      <CollapsibleTrigger className="text-sm text-primary underline decoration-dotted">Log (last lines)</CollapsibleTrigger>
      <CollapsibleContent>
        <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap">{log || 'starting…'}</pre>
      </CollapsibleContent>
    </Collapsible>
  )
}

function RunningCard({ job }: { job: S['RetrainJob'] }) {
  const { stop } = useRetrainActions()
  const [confirm, setConfirm] = useState(false)
  const pct = job.epoch && job.epochs_total ? Math.min(100, Math.round((job.epoch / job.epochs_total) * 100)) : null
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-lg font-semibold">Training in progress</h2>
      <div className="space-y-3 rounded-xl border p-5" role="status" aria-live="polite">
        <div className="flex items-center gap-2 font-medium"><Hourglass className="size-4" /> {job.kind_label} running · {job.product}</div>
        {pct != null
          ? <><Progress value={pct} /><div className="text-sm text-muted-foreground">Epoch {job.epoch} of {job.epochs_total} · {job.elapsed} elapsed</div></>
          : <div className="text-sm text-muted-foreground">{job.elapsed} elapsed · started {job.started ? formatDate(job.started) : ''}. Scoring the current model first.</div>}
        <Button variant="outline" onClick={() => setConfirm(true)} disabled={stop.isPending}><Square data-icon="inline-start" /> Stop</Button>
        <LogBox log={job.log} />
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Stop training?" destructive confirmLabel="Stop training"
        description="Nothing is saved from a stopped run, and the current model stays in use."
        onConfirm={() => { setConfirm(false); stop.mutate(undefined, { onError: (e) => toast.error('Could not stop', { description: String(e) }) }) }} />
    </section>
  )
}

function ResultCard({ job }: { job: S['RetrainJob'] }) {
  const { dismiss } = useRetrainActions()
  const tone = job.tone === 'green' ? 'text-pass' : job.tone === 'red' ? 'text-defect' : 'text-warn'
  const Icon = job.tone === 'green' ? Check : job.tone === 'red' ? X : CircleMinus
  const [head, ...rest] = (job.line ?? '').split(/(?<=\.)\s/)
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-lg font-semibold">Last training run</h2>
      <div className="space-y-3 rounded-xl border p-5">
        <div className="flex items-start gap-2"><Icon className={cn('mt-0.5 size-4 shrink-0', tone)} /><p><b>{head}</b> {rest.join(' ')}</p></div>
        <p className="text-sm text-muted-foreground">{job.product} · {plural(job.epochs ?? 0, 'epoch')} · started {job.started ? formatDate(job.started) : ''}</p>
        <LogBox log={job.log} open={!!job.failed} />
        <Button variant="outline" onClick={() => dismiss.mutate()} disabled={dismiss.isPending}><Check data-icon="inline-start" /> Done</Button>
      </div>
    </section>
  )
}

function History({ domain }: { domain: string }) {
  const history = useRetrainHistory(domain)
  return (
    <section>
      <h2 className="mb-3 text-lg font-semibold">Training history</h2>
      <Async query={history}>
        {(runs) => !runs.length ? (
          <EmptyState title="This model has not been retrained yet." />
        ) : (
          <ol className="ml-1.5">
            {runs.map((run, i) => {
              const dot = run.kind === 'promoted' ? 'bg-primary' : run.kind === 'rejected' ? 'bg-defect' : 'bg-muted-foreground'
              return (
                <li key={run.run} className="relative pb-7 pl-7">
                  <span className={cn('absolute top-1 -left-1.5 z-10 size-3 rounded-full', dot)} />
                  {i < runs.length - 1 && <span className="absolute top-2.5 -bottom-2.5 left-[-1px] w-0.5 bg-border" />}
                  <div className="space-y-1.5">
                    <div className="text-xs text-muted-foreground">{run.when}</div>
                    <div className="text-base font-semibold">{run.title}</div>
                    <p className="max-w-2xl text-sm text-foreground/80">{run.summary}</p>
                    <Collapsible>
                      <CollapsibleTrigger className="text-sm text-primary hover:underline">Show safety checks</CollapsibleTrigger>
                      <CollapsibleContent className="mt-2 max-w-2xl space-y-3 rounded-lg bg-muted/60 p-4">
                        <ul className="space-y-3">
                          {run.checks.map((c) => <CheckRow key={c.title} icon={c.passed ? 'check_circle' : 'cancel'} title={c.title} detail={c.detail} />)}
                        </ul>
                        {run.control_note && <p className="text-sm text-muted-foreground">{run.control_note}</p>}
                        <p className="text-xs text-muted-foreground">
                          <code>{run.run}</code> · {run.meta}<br />
                          Overall score is mAP50-95, lenient score is mAP50. Defect types with fewer than {run.min_class_boxes} test examples are not judged.
                        </p>
                      </CollapsibleContent>
                    </Collapsible>
                  </div>
                </li>
              )
            })}
          </ol>
        )}
      </Async>
    </section>
  )
}

export function RetrainPage() {
  const app = useApp()
  const job = useRetrainJob()
  const readiness = useReadiness(app.domain, 30)
  const j = job.data
  return (
    <>
      <PageHeader title="Retrain" subtitle="Send doubtful detections to human review, collect the corrections, then retrain here." />
      {readiness.data && <ModelInUse model={readiness.data.model} />}
      {j?.state === 'running' ? <RunningCard job={j} />
        : j?.state === 'finished' ? <ResultCard job={j} />
        : <ReadyCard domain={app.domain} />}
      <History domain={app.domain} />
    </>
  )
}
