import { Download, FileText, Table2 } from 'lucide-react'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useGenerateReport, useReports } from '@/api/hooks'
import type { S } from '@/api/client'
import { JobProgress } from '@/components/JobProgress'
import { PageHeader } from '@/components/PageHeader'
import { Async } from '@/components/States'
import { Button, buttonVariants } from '@/components/ui/button'
import { formatDate } from '@/lib/format'

export function ReportsPage() {
  const qc = useQueryClient()
  const reports = useReports()
  const generate = useGenerateReport()
  const [jobId, setJobId] = useState<string | null>(null)
  const [made, setMade] = useState<S['ReportFile'] | null>(null)

  async function start() {
    setMade(null)
    try {
      setJobId((await generate.mutateAsync()).job_id)
    } catch (e) {
      toast.error('Could not build the report', { description: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <>
      <PageHeader title="Reports"
        subtitle="A PDF audit report covering model versions, retraining (with charts), the annotator audit trail and the detection log, plus every table as CSV/JSON." />
      <div className="flex flex-wrap items-center gap-3">
        <Button size="lg" className="h-10 px-4 text-base" disabled={!!jobId || generate.isPending} onClick={start}>
          <FileText data-icon="inline-start" /> Generate audit report (PDF)
        </Button>
        <a href="/api/audit/exports.zip" download className={buttonVariants({ variant: 'outline', size: 'lg' }) + ' h-10'}>
          <Table2 data-icon="inline-start" /> Export all tables (CSV / JSON)
        </a>
      </div>

      <div className="mt-4 space-y-3">
        {jobId && (
          <JobProgress jobId={jobId} quiet label="Building the report…" onDone={(job) => {
            setJobId(null)
            if (job.status === 'done') setMade((job.result as { report: S['ReportFile'] }).report)
            void qc.invalidateQueries({ queryKey: ['reports'] })
          }} />
        )}
        {made && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-pass/30 bg-pass/5 p-3 text-sm">
            <span className="text-pass">Report saved: <code>{made.name}</code> · {made.size_kb} KB</span>
            {made.url && <a href={made.url} download className={buttonVariants({ variant: 'outline', size: 'sm' })}><Download data-icon="inline-start" /> Download PDF</a>}
          </div>
        )}
      </div>

      <section className="mt-8">
        <h2 className="mb-2 text-sm font-medium text-muted-foreground">Previous reports</h2>
        <Async query={reports}>
          {(list) => !list.length ? (
            <p className="text-sm text-muted-foreground">No reports yet. Generate the first one above.</p>
          ) : (
            <ul className="divide-y rounded-xl border">
              {list.slice(0, 5).map((r) => (
                <li key={r.name} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
                  <code className="text-[13px]">{r.name}</code>
                  <span className="text-muted-foreground">{r.size_kb} KB · {formatDate(new Date(r.modified * 1000).toISOString())}</span>
                  {r.url && <a href={r.url} download className={buttonVariants({ variant: 'ghost', size: 'sm' }) + ' ml-auto'}><Download data-icon="inline-start" /> Download</a>}
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>
    </>
  )
}
