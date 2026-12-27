import { FolderOpen, Play, Upload } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router'
import { toast } from 'sonner'
import { uploadImages, useRuns, useStartInspection } from '@/api/hooks'
import { useApp } from '@/app/AppContext'
import { AppLink } from '@/components/AppLink'
import { Dropzone } from '@/components/Dropzone'
import { InspectionWorkflow } from '@/components/InspectionWorkflow'
import { NativeSelect } from '@/components/NativeSelect'
import { Segmented } from '@/components/Segmented'
import { JobProgress } from '@/components/JobProgress'
import { PageHeader } from '@/components/PageHeader'
import { StatusChip } from '@/components/StatusChip'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Slider } from '@/components/ui/slider'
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
  const [method, setMethod] = useState<'folder' | 'upload'>('folder')
  const [report, setReport] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const start = useStartInspection()

  const folderInfo = app.folders.find((f) => f.name === app.folder)
  const count = method === 'upload' ? files.length : folderInfo?.images ?? 0
  const busy = uploading || start.isPending || !!jobId
  const nothing = !count

  async function run() {
    try {
      let folder = app.folder
      if (method === 'upload') {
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
      <InspectionWorkflow step="Inspect" />
      <PageHeader title="Inspect" subtitle="Choose the images to inspect. You can review the results before sending any images to Label Studio." />
      <section aria-label="New inspection" className="space-y-4 rounded-xl border bg-card p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">Image source</h2>
          <Segmented<'folder' | 'upload'> value={method} onChange={setMethod} disabled={busy}
            options={[{ value: 'folder', label: 'Existing folder' }, { value: 'upload', label: 'Upload images' }]} />
        </div>
        {method === 'folder' ? (
          <label className="flex flex-wrap items-center gap-3 text-sm">
            <FolderOpen aria-hidden size={18} className="text-muted-foreground" />
            <span>Input folder</span>
            <NativeSelect aria-label="Input folder" value={app.folder} disabled={busy} onChange={(e) => app.setFolder(e.target.value)}>
              {app.folders.map((folder) => <option key={folder.name} value={folder.name}>{folder.name} · {plural(folder.images, 'image')}</option>)}
            </NativeSelect>
          </label>
        ) : (
          <fieldset disabled={busy} className="min-w-0 border-0 p-0">
            <legend className="sr-only">Upload images to inspect</legend>
            <Dropzone files={files} onChange={setFiles} />
          </fieldset>
        )}
        <details className="rounded-lg border px-3 py-2 text-sm">
          <summary className="cursor-pointer font-medium">Inspection settings <span className="font-normal text-muted-foreground">· Confidence <span data-testid="conf-value">{app.conf.toFixed(2)}</span></span></summary>
          <div className="flex flex-wrap items-center gap-3 pt-3">
            <Slider aria-label="Confidence threshold" min={0.05} max={1} step={0.05} value={[app.conf]} disabled={busy}
              className="w-40" onValueChange={(v) => app.setConf(Array.isArray(v) ? v[0] : v)} />
            <Button variant="link" size="sm" disabled={busy || app.conf === app.product.suggested_conf}
              onClick={() => app.setConf(app.product.suggested_conf)}>Use suggested {app.product.suggested_conf.toFixed(2)}</Button>
          </div>
          <p className="mt-1 text-muted-foreground">Detections below this confidence are hidden. Lower the threshold if you want to review more uncertain detections.</p>
        </details>
        <div className="flex flex-wrap items-center justify-between gap-4 border-t pt-4">
          <div className="flex items-center gap-2 text-sm">
            <Switch id="report" checked={report} onCheckedChange={setReport} disabled={busy} />
            <Label htmlFor="report" className="cursor-pointer">Also build a PDF inspection report</Label>
          </div>
          <Button size="lg" disabled={busy || nothing} onClick={run}>
            {method === 'upload' ? <Upload data-icon="inline-start" /> : <Play data-icon="inline-start" />}
            {uploading ? 'Uploading…' : `Inspect ${plural(count, 'image')}`}
          </Button>
        </div>
        {nothing && <p className="text-sm text-muted-foreground">{method === 'upload' ? 'Choose images to start an inspection.' : 'This folder has no images. Choose a different folder or upload images.'}</p>}
        {jobId && (
          <JobProgress jobId={jobId} quiet onDone={(job) => {
            setJobId(null)
            if (job.status === 'done') {
              const result = job.result as { run_id: string }
              void navigate({ pathname: `/inspect/runs/${result.run_id}`, search })
            }
          }} />
        )}
      </section>
      <RecentRuns />
    </>
  )
}
