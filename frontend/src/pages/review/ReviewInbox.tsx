import { ChevronRight, RefreshCw } from 'lucide-react'
import { useReviewProgress, useReviewRuns } from '@/api/hooks'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { InspectionAction } from '@/components/InspectionWorkflow'
import { PageHeader } from '@/components/PageHeader'
import { Async, EmptyState } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Button, buttonVariants } from '@/components/ui/button'
import { formatDate, plural } from '@/lib/format'

export function ReviewInbox() {
  const { domain, product } = useApp()
  const progress = useReviewProgress(domain)
  const runs = useReviewRuns(domain)
  const details = new Map(runs.data?.map((run) => [run.run, run]))

  return (
    <>
      <PageHeader title="Review inbox" subtitle={`Choose a ${product.label} inspection to review or collect its corrections.`}>
        <Button variant="outline" disabled={progress.isFetching} onClick={() => void progress.refetch()}>
          <RefreshCw data-icon="inline-start" /> Refresh status
        </Button>
      </PageHeader>
      <Async query={progress}>
        {(status) => {
          if (!status.online) return <InspectionAction title="Review status is unavailable">
            Check that Label Studio is running and that the app can access the review project, then refresh the status.
          </InspectionAction>
          if (!status.project_found) return <EmptyState title={`Review project “${status.project_title}” is missing`}>
            Ask the person who manages this system to set up the Label Studio project.
          </EmptyState>
          if (!status.queued) return <EmptyState title="No inspections in review"
            action={<AppLink to="/review/queue" className={buttonVariants()}>Choose images for review</AppLink>}>
            Send images to Label Studio from an inspection to see it here.
          </EmptyState>

          const priority = (item: (typeof status.inspections)[number]) => item.not_collected ? 0 : item.remaining ? 1 : 2
          const inspections = [...status.inspections].sort((a, b) => priority(a) - priority(b) || b.run.localeCompare(a.run))
          const otherTasks = status.queued - inspections.reduce((count, inspection) => count + inspection.queued, 0)
          return (
            <div className="space-y-4">
              {inspections.length > 0 && (
                <ul aria-label="Inspections in review" className="divide-y overflow-hidden rounded-xl border bg-card">
                  {inspections.map((inspection) => {
                    const run = details.get(inspection.run)
                    const date = formatDate(run?.run_time) || inspection.run
                    const statusLabel = inspection.not_collected ? 'Ready to collect' : inspection.remaining ? 'Awaiting review' : 'Complete'
                    return (
                      <li key={inspection.run}>
                        <AppLink to={`/review/progress?run=${encodeURIComponent(inspection.run)}`}
                          className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-2 px-4 py-4 hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary sm:grid-cols-[minmax(0,1fr)_auto_auto]">
                          <div className="min-w-0">
                            <div className="break-words font-semibold">Inspection {date}</div>
                            <div className="break-words text-sm text-muted-foreground">
                              {run?.input_folder && `${run.input_folder} · `}{plural(inspection.queued, 'review task')}
                            </div>
                          </div>
                          <div className="col-start-1 row-start-2 flex flex-wrap items-center gap-2 text-sm sm:col-start-2 sm:row-start-1">
                            <StatusChip tone={priority(inspection) === 2 ? 'pass' : 'warn'}>{statusLabel}</StatusChip>
                            {inspection.not_collected > 0 && <span>{inspection.not_collected} to collect</span>}
                            {inspection.remaining > 0 && <span className="text-muted-foreground">{inspection.remaining} to review</span>}
                          </div>
                          <ChevronRight aria-hidden className="col-start-2 row-span-2 row-start-1 size-5 text-muted-foreground sm:col-start-3 sm:row-span-1" />
                        </AppLink>
                      </li>
                    )
                  })}
                </ul>
              )}
              <details className="rounded-xl border bg-card p-4" open={!inspections.length}>
                <summary className="cursor-pointer text-sm font-medium">Project-wide review tools</summary>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                  <p className="max-w-xl text-sm text-muted-foreground">
                    {otherTasks > 0 && `${plural(otherTasks, 'task')} with no inspection link can be found here. `}
                    Use this view to check or collect reviews across the whole {product.label} project.
                  </p>
                  <AppLink to="/review/project" className={buttonVariants({ variant: 'outline' })}>Open project-wide tools</AppLink>
                </div>
              </details>
            </div>
          )
        }}
      </Async>
    </>
  )
}
