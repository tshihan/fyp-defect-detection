import { ImagePlus, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'

const ACCEPT = '.jpg,.jpeg,.png,.bmp,.tif,.tiff'
const OK = /\.(jpe?g|png|bmp|tiff?)$/i

/** Drag-and-drop (or click) image picker with thumbnails and remove buttons. */
export function Dropzone({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const urls = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files])
  useEffect(() => () => urls.forEach(URL.revokeObjectURL), [urls])

  const add = (list: FileList | null) => {
    if (!list) return
    const incoming = [...list].filter((f) => OK.test(f.name))
    const known = new Set(files.map((f) => f.name + f.size))
    onChange([...files, ...incoming.filter((f) => !known.has(f.name + f.size))])
  }

  return (
    <div className="space-y-3">
      <div
        role="button" tabIndex={0}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }}
        className={cn('flex cursor-pointer flex-col items-center gap-1 rounded-xl border-2 border-dashed p-6 text-center transition-colors',
          over ? 'border-primary bg-primary/5' : 'hover:bg-muted/50')}
      >
        <ImagePlus className="size-6 text-muted-foreground" />
        <div className="text-sm font-medium">Drop images here, or click to choose</div>
        <div className="text-xs text-muted-foreground">jpg, png, bmp or tiff. Optional: without uploads, the selected input folder is used.</div>
        <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" data-testid="file-input"
          onChange={(e) => { add(e.target.files); e.target.value = '' }} />
      </div>
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <li key={f.name + f.size} className="group relative">
              <img src={urls[i]} alt={f.name} title={f.name} className="size-16 rounded-md border object-cover" />
              <button type="button" aria-label={`Remove ${f.name}`}
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                className="absolute -top-1.5 -right-1.5 hidden rounded-full border bg-background p-0.5 shadow group-hover:block focus-visible:block">
                <X className="size-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
