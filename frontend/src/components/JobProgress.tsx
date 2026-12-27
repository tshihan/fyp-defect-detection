import { Loader2 } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { useJob } from '@/api/hooks'
import type { S } from '@/api/client'
import { Progress } from '@/components/ui/progress'
import { ErrorState } from './States'

/**
 * Follows a background job (polling every second) and shows its progress. Calls onDone(job) once when it
 * finishes and shows a toast, so the page can move on (open the run, refresh a list…).
 */
export function JobProgress({ jobId, label, onDone, quiet, pollInBackground, onTrackingError }: {
  jobId: string
  label?: string
  onDone?: (job: S['Job']) => void
  pollInBackground?: boolean
  onTrackingError?: () => void
  /** No toast on success (the page shows its own outcome). */
  quiet?: boolean
}) {
  const { data: job, error } = useJob(jobId, pollInBackground)
  const fired = useRef<string | null>(null)

  useEffect(() => {
    if (!job || fired.current === job.id) return
    if (job.status === 'done') {
      fired.current = job.id
      if (!quiet) toast.success(`${job.title} finished`)
      onDone?.(job)
    } else if (job.status === 'failed') {
      fired.current = job.id
      toast.error(`${job.title} failed`, { description: job.error ?? undefined })
      onDone?.(job)
    }
  }, [job, onDone, quiet])

  useEffect(() => {
    if (error) onTrackingError?.()
  }, [error, onTrackingError])

  if (error) return <ErrorState error={error} title="Lost track of the job" />
  if (job?.status === 'failed') return <ErrorState error={job.error} title={`${job.title} failed`} />
  if (job?.status === 'done') return null
  const pct = job?.progress != null ? Math.round(job.progress * 100) : null
  return (
    <div className="space-y-2 rounded-xl border p-4" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-sm font-medium">
        <Loader2 className="size-4 animate-spin" /> {label ?? job?.title ?? 'Working…'}
      </div>
      <Progress value={pct} />
      <div className="text-xs text-muted-foreground">{job?.message || 'Starting…'}{pct != null && ` · ${pct}%`}</div>
    </div>
  )
}
