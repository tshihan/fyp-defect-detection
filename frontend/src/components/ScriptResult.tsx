import { CheckCircle2, XCircle } from 'lucide-react'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { cn } from '@/lib/utils'

/** Outcome of a Label Studio script: one clear line, with the script's output tucked away. */
export function ScriptResult({ ok, okText, failText, log }: { ok: boolean; okText: string; failText: string; log?: string }) {
  return (
    <div className={cn('space-y-2 rounded-xl border p-3 text-sm', ok ? 'border-pass/30 bg-pass/5' : 'border-defect/30 bg-defect/5')}>
      <div className={cn('flex items-center gap-2 font-medium', ok ? 'text-pass' : 'text-defect')}>
        {ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />} {ok ? okText : failText}
      </div>
      <Collapsible defaultOpen={!ok}>
        <CollapsibleTrigger className="text-xs text-primary underline decoration-dotted">Script output</CollapsibleTrigger>
        <CollapsibleContent>
          <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-muted p-3 text-xs whitespace-pre-wrap">{log || '(no output)'}</pre>
        </CollapsibleContent>
      </Collapsible>
    </div>
  )
}
