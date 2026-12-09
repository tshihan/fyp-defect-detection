import { AlertTriangle, CheckCircle2, Pause, Play, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { inspectSingle, useFolderImages } from '@/api/hooks'
import type { S } from '@/api/client'
import { useApp } from '@/app/AppContext'
import { ImageWithBoxes } from '@/components/ImageWithBoxes'
import { PageHeader } from '@/components/PageHeader'
import { Loading } from '@/components/States'
import { StatusChip } from '@/components/StatusChip'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Slider } from '@/components/ui/slider'
import { prettyClass } from '@/lib/format'

type Status = 'idle' | 'running' | 'paused' | 'done'
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const NONE: S['FolderImage'][] = []

export function ConveyorPage() {
  const app = useApp()
  const images = useFolderImages(app.folder)
  const list = images.data?.images ?? NONE

  const [fps, setFps] = useState(1)
  const [status, setStatus] = useState<Status>('idle')
  const [index, setIndex] = useState(0)            // images finished so far
  const [counts, setCounts] = useState({ pass: 0, defect: 0 })
  const [current, setCurrent] = useState<S['SingleResult'] | null>(null)
  const [error, setError] = useState<string | null>(null)
  // The loop reads these through refs, so changing speed or threshold applies to the next image
  const fpsRef = useRef(fps)
  const confRef = useRef(app.conf)
  useEffect(() => { fpsRef.current = fps; confRef.current = app.conf }, [fps, app.conf])
  const indexRef = useRef(0)

  useEffect(() => {
    if (status !== 'running') return
    let cancelled = false
    void (async () => {
      while (!cancelled && indexRef.current < list.length) {
        const started = performance.now()
        try {
          const r = await inspectSingle({ domain: app.domain, folder: app.folder, filename: list[indexRef.current].filename, conf: confRef.current })
          if (cancelled) return // paused or stopped while this image was being checked: it is checked again on resume
          setCurrent(r)
          setCounts((c) => (r.detections.length ? { ...c, defect: c.defect + 1 } : { ...c, pass: c.pass + 1 }))
          indexRef.current += 1
          setIndex(indexRef.current)
        } catch (e) {
          if (!cancelled) { setError(e instanceof Error ? e.message : String(e)); setStatus('paused') }
          return
        }
        await sleep(Math.max(0, 1000 / fpsRef.current - (performance.now() - started)))
      }
      if (!cancelled) setStatus('done')
    })()
    return () => { cancelled = true }
  }, [status, list, app.domain, app.folder])

  const reset = () => { indexRef.current = 0; setIndex(0); setCounts({ pass: 0, defect: 0 }); setCurrent(null); setError(null) }
  const start = () => { reset(); setStatus('running') }
  const stop = () => { setStatus('idle'); reset() }
  const total = list.length
  const n = current?.detections.length ?? 0

  return (
    <>
      <PageHeader title="Conveyor demo" subtitle="Streams the input folder through the detector one image at a time, like parts passing an inspection camera on a line." />
      <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex items-center gap-3 text-sm">
          <span className="text-muted-foreground">Speed</span>
          <div className="w-40 px-1"><Slider aria-label="Speed in images per second" min={0.5} max={5} step={0.5} value={[fps]} onValueChange={(v) => setFps(Array.isArray(v) ? v[0] : v)} /></div>
          <span className="w-24 tabular-nums">{fps.toFixed(1)} images/s</span>
        </div>
        <div className="flex gap-2">
          {status === 'idle' || status === 'done' ? (
            <Button disabled={!total || images.isPending} onClick={start}><Play data-icon="inline-start" /> Start conveyor</Button>
          ) : status === 'running' ? (
            <Button variant="outline" onClick={() => setStatus('paused')}><Pause data-icon="inline-start" /> Pause</Button>
          ) : (
            <Button onClick={() => { setError(null); setStatus('running') }}><Play data-icon="inline-start" /> Resume</Button>
          )}
          {status !== 'idle' && <Button variant="ghost" onClick={stop}><Square data-icon="inline-start" /> Stop</Button>}
        </div>
      </div>

      {images.isPending && <Loading />}
      {!images.isPending && !total && <p className="text-sm text-muted-foreground">No images found in the {app.folder} folder. Pick another folder above.</p>}
      {error && <p role="alert" className="mb-3 text-sm text-defect">{error}</p>}

      {total > 0 && (
        <div className="space-y-3" data-testid="conveyor-stage">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="font-medium tabular-nums">
              {status === 'done' ? `Run complete · ${total} images` : status === 'idle' ? `${total} images ready` : `${index} / ${total}`}
            </span>
            {current && status !== 'done' && <code className="text-xs text-muted-foreground">{current.filename}</code>}
            <StatusChip tone="pass">Pass {counts.pass}</StatusChip>
            <StatusChip tone="defect">Defect {counts.defect}</StatusChip>
          </div>
          <Progress value={total ? (index / total) * 100 : 0} />
          <div className="flex min-h-[20rem] flex-col items-center gap-3 rounded-xl border bg-muted/30 p-4">
            {current ? (
              <>
                {n ? (
                  <StatusChip tone="defect" icon={<AlertTriangle className="size-3.5" />} className="px-3 py-1 text-sm">
                    Defect: {n} found ({[...new Set(current.detections.map((d) => prettyClass(d.class)))].sort().join(', ')})
                  </StatusChip>
                ) : (
                  <StatusChip tone="pass" icon={<CheckCircle2 className="size-3.5" />} className="px-3 py-1 text-sm">Pass: no defects found</StatusChip>
                )}
                {current.image_url && (
                  <ImageWithBoxes src={current.image_url} width={current.image_width} height={current.image_height}
                    boxes={current.detections.map((d) => ({ class: d.class, xyxy: d.bbox_xyxy, confidence: d.confidence }))}
                    imgClassName="max-h-[52vh] w-auto" alt={current.filename} />
                )}
              </>
            ) : (
              <p className="m-auto text-sm text-muted-foreground">Press Start to send the images through the detector.</p>
            )}
          </div>
        </div>
      )}
    </>
  )
}
