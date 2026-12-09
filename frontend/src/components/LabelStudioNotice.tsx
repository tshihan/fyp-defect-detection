import { CloudOff } from 'lucide-react'
import { useLabelStudio } from '@/api/hooks'

/** Shown on pages that need Label Studio when it isn't running. */
export function LabelStudioNotice({ doing }: { doing: string }) {
  const ls = useLabelStudio()
  if (!ls.data || ls.data.online) return null
  return (
    <div role="status" className="mb-4 flex items-start gap-2 rounded-xl border border-warn/30 bg-warn/10 p-3 text-sm text-warn">
      <CloudOff className="mt-0.5 size-4 shrink-0" />
      <span>
        Label Studio is not running, so images can't be {doing}. Start everything with <code>./start_all.sh</code>{' '}
        (or <code>./module2/start_labelstudio.sh</code>), then refresh this page.
      </span>
    </div>
  )
}
