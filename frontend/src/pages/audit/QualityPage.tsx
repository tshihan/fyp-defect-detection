import { ArrowRight, Info } from 'lucide-react'
import { useState } from 'react'
import { useQuality } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { Hint } from '@/components/Hint'
import { StatusIcon } from '@/components/StatusIcon'
import { Async } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

const RATING = {
  Good: { pill: 'bg-pass/10 text-pass', bar: 'bg-pass/70' },
  Fair: { pill: 'bg-warn/10 text-warn', bar: 'bg-warn/70' },
  Weak: { pill: 'bg-defect/10 text-defect', bar: 'bg-defect/60' },
} as const
const TONE_TEXT: Record<string, string> = { good: 'text-pass', bad: 'text-defect', same: 'text-muted-foreground' }

function AnswerCard({ a, raw }: { a: S['Answer']; raw: boolean }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border p-4">
      <span className="text-sm text-muted-foreground">{a.question}</span>
      <div className="flex items-center gap-2 text-xl leading-tight font-bold">
        <StatusIcon icon={a.color} className="size-[22px]" /> {a.answer}
      </div>
      <span className="text-sm text-muted-foreground">{a.why}</span>
      {raw && <code className="text-xs text-muted-foreground">{a.raw}</code>}
    </div>
  )
}

function LineCard({ c, raw }: { c: S['LineCard']; raw: boolean }) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border p-4">
      <Hint text={c.help} className="self-start text-sm text-muted-foreground"><span className="underline decoration-dotted">{c.label}</span></Hint>
      <div className="flex items-baseline gap-2.5 tabular-nums">
        <span className="text-xl text-muted-foreground">{c.before}</span>
        <ArrowRight className="size-4 self-center text-muted-foreground" />
        <span className="text-4xl leading-none font-bold">{c.after}</span>
        <span className="text-sm text-muted-foreground">{c.unit}</span>
      </div>
      <span className={cn('text-sm font-semibold', TONE_TEXT[c.tone])}>{c.verdict}</span>
      {raw && <code className="text-xs text-muted-foreground">{c.raw}</code>}
    </div>
  )
}

function ClassRows({ rows, raw }: { rows: S['ClassRow'][]; raw: boolean }) {
  const order = { Weak: 0, Fair: 1, Good: 2 } as const
  const sorted = [...rows].sort((a, b) => order[a.rating as keyof typeof order] - order[b.rating as keyof typeof order] || a.ap50 - b.ap50)
  return (
    <ul className="divide-y rounded-xl border">
      {sorted.map((r) => {
        const style = RATING[r.rating as keyof typeof RATING] ?? RATING.Weak
        return (
          <li key={r.name} className="grid grid-cols-[minmax(0,1.2fr)_64px_minmax(60px,1fr)_minmax(0,0.9fr)] items-center gap-4 px-4 py-2.5 max-sm:grid-cols-[1fr_64px]">
            <div className="leading-tight">
              <b className="font-semibold">{r.name}</b>
              {r.note && <div className="text-xs text-muted-foreground">{raw ? r.note_raw : r.note}</div>}
            </div>
            <span className={cn('rounded-full py-0.5 text-center text-xs font-semibold', style.pill)}>{r.rating}</span>
            <div className="h-2 overflow-hidden rounded bg-muted max-sm:hidden" role="img" aria-label={`Score ${Math.round(r.ap50 * 100)} of 100`}>
              <div className={cn('h-full rounded', style.bar)} style={{ width: `${r.ap50 * 100}%` }} />
            </div>
            <div className="flex flex-col items-end text-sm leading-tight font-semibold tabular-nums max-sm:hidden">
              <span className={TONE_TEXT[r.tone]}>{r.change}</span>
              {raw && <span className="text-xs font-normal text-muted-foreground">{r.raw}</span>}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function Versions({ versions }: { versions: S['VersionRow'][] }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">All versions</h2>
      <ul className="divide-y rounded-xl border">
        {versions.map((v) => (
          <li key={v.file}>
            <Collapsible>
              <CollapsibleTrigger className="flex w-full flex-col gap-0.5 px-4 py-3 text-left hover:bg-muted/50">
                <span className="flex flex-wrap items-center gap-2">
                  <b className="text-base">v{v.version}</b>
                  {v.current && <StatusChip tone="info">In use</StatusChip>}
                  <span className="text-sm text-muted-foreground">{v.when}</span>
                </span>
                <span className="text-sm text-foreground/85 italic">{v.summary}</span>
              </CollapsibleTrigger>
              <CollapsibleContent className="px-4 pb-3 text-sm text-muted-foreground">
                {v.facts.map((f, i) => <span key={f}>{i > 0 && ' · '}{f.startsWith('steel') || f.startsWith('pcb') ? <code>{f}</code> : f}</span>)}
              </CollapsibleContent>
            </Collapsible>
          </li>
        ))}
      </ul>
    </section>
  )
}

function QualityView({ q }: { q: S['Quality'] }) {
  const [raw, setRaw] = useState(false)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-sm text-muted-foreground"><code className="text-[13px]">{q.file}</code> · {q.since}</div>
          <h1 className="text-3xl leading-tight font-bold tracking-tight">Model v{q.version} in use</h1>
        </div>
        <div className="flex items-center gap-2">
          <Switch id="raw" checked={raw} onCheckedChange={setRaw} />
          <Hint text="Show the exact test scores behind each answer, for copying into reports.">
            <Label htmlFor="raw" className="cursor-pointer">Show raw scores</Label>
          </Hint>
        </div>
      </div>

      {q.later_not_promoted && (
        <p className="-mt-3 flex items-center gap-1.5 text-sm text-muted-foreground"><Info className="size-4" /> {q.later_not_promoted}</p>
      )}
      {q.intro && <p className="max-w-3xl text-foreground/80">{q.intro}</p>}

      {q.answers.length > 0 && (
        <div className="grid gap-3 md:grid-cols-3">{q.answers.map((a) => <AnswerCard key={a.question} a={a} raw={raw} />)}</div>
      )}

      <div className={cn('grid gap-6', q.line.length > 0 && q.classes.length > 0 && 'xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]')}>
        {q.line.length > 0 && (
          <section>
            <h2 className="mb-2 text-lg font-semibold">What changed on the line</h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">{q.line.map((c) => <LineCard key={c.label} c={c} raw={raw} />)}</div>
          </section>
        )}
        {q.classes.length > 0 ? (
          <section>
            <h2 className="mb-2 text-lg font-semibold">Each defect type</h2>
            <ClassRows rows={q.classes} raw={raw} />
            <p className="mt-2 text-sm text-muted-foreground">{q.legend}{q.class_footer && ` ${q.class_footer}`}</p>
          </section>
        ) : q.no_scores_hint && (
          <p className="text-sm text-muted-foreground">{q.no_scores_hint}</p>
        )}
      </div>

      <Versions versions={q.versions} />
    </div>
  )
}

export function QualityPage() {
  const app = useApp()
  const quality = useQuality(app.domain)
  return <Async query={quality}>{(q) => <QualityView key={q.domain} q={q} />}</Async>
}
