import { Play } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router'
import { toast } from 'sonner'
import { uploadImages, useRuns, useStartInspection } from '@/api/hooks'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { Dropzone } from '@/components/Dropzone'
import { JobProgress } from '@/components/JobProgress'
import { PageHeader } from '@/components/PageHeader'
import { StatusChip } from '@/components/StatusChip'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { formatDate, plural } from '@/lib/format'

function RecentRuns() {
  const { domain } = useApp()
  const runs = useRuns(domain)
  const list = (runs.data ?? []).slice(0, 5)
  if (!list.length) return null
  return (
    <section className="mt-8">
      <h2 className="mb-2 text-sm font-medium text-muted-foreground">Recent inspections</h2>
      <ul className="divide-y rounded-xl border">
        {list.map((r) => (
          <li key={r.run}>
            <AppLink to={`/inspect/runs/${r.run}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm hover:bg-muted/50">
              <span className="font-medium">{formatDate(r.run_time) || r.run}</span>
              <span className="text-muted-foreground">{plural(r.images, 'image')}{r.input_folder ? ` · ${r.input_folder}` : ''}</span>
              <span className="ml-auto flex gap-1.5">
                {r.defect_images ? <StatusChip tone="defect">{r.defect_images} defect</StatusChip> : null}
                {r.images - r.defect_images ? <StatusChip tone="pass">{r.images - r.defect_images} pass</StatusChip> : null}
              </span>
            </AppLink>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function InspectPage() {
  const app = useApp()
  const navigate = useNavigate()
  const { search } = useLocation()
  const [files, setFiles] = useState<File[]>([])
  const [report, setReport] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const start = useStartInspection()

  const folderInfo = app.folders.find((f) => f.name === app.folder)
  const source = files.length
    ? `${plural(files.length, 'uploaded image')}`
    : `${folderInfo?.images ?? 0} images in the ${app.folder} folder`
  const busy = uploading || start.isPending || !!jobId
  const nothing = !files.length && !folderInfo?.images

  async function run() {
    try {
      let folder = app.folder
      if (files.length) {
        setUploading(true)
        folder = (await uploadImages(app.domain, files)).folder
        setUploading(false)
      }
      const { job_id } = await start.mutateAsync({ domain: app.domain, folder, conf: app.conf, report })
      setJobId(job_id)
    } catch (e) {
      setUploading(false)
      toast.error('Could not start the inspection', { description: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <>
      <PageHeader title="Inspect" subtitle="Run the detector on production images and see which parts pass. Upload images, or inspect the input folder chosen above." />
      <div className="max-w-3xl space-y-4">
        <Dropzone files={files} onChange={setFiles} />
        <div className="flex items-center gap-2">
          <Switch id="report" checked={report} onCheckedChange={setReport} disabled={busy} />
          <Label htmlFor="report" className="cursor-pointer">Also build a PDF inspection report</Label>
        </div>
        <Button size="lg" className="h-10 px-4 text-base" disabled={busy || nothing} onClick={run}>
          <Play data-icon="inline-start" /> {uploading ? 'Uploading…' : `Inspect ${source}`}
        </Button>
        {nothing && <p className="text-sm text-muted-foreground">The {app.folder} folder has no images. Pick another folder above or upload some.</p>}
        {jobId && (
          <JobProgress jobId={jobId} quiet onDone={(job) => {
            setJobId(null)
            if (job.status === 'done') {
              const result = job.result as { run_id: string }
              void navigate({ pathname: `/inspect/runs/${result.run_id}`, search })
            }
          }} />
        )}
      </div>
      <RecentRuns />
    </>
  )
}
