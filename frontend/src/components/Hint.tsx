import type { ReactNode } from 'react'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

/** Hover/focus explanation around any inline content. */
export function Hint({ text, children, className }: { text: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<span className={className} />}>{children}</TooltipTrigger>
      <TooltipContent className="max-w-xs whitespace-pre-line">{text}</TooltipContent>
    </Tooltip>
  )
}
