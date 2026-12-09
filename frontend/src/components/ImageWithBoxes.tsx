import { useState } from 'react'
import { classColor } from '@/lib/format'
import { cn } from '@/lib/utils'

export type BoxItem = {
  class: string
  xyxy: number[]
  confidence?: number | null
  /** Overrides the per-class colour (the review record colours by what the reviewer did). */
  color?: string
  /** Text drawn above the box; defaults to the class name. */
  label?: string
}

/**
 * An image with its boxes drawn as an SVG on top, in the image's own pixel coordinates, so they stay
 * aligned at any display size. Hovering a box shows its class and confidence.
 */
export function ImageWithBoxes({
  src, width, height, boxes, hiddenClasses, showLabels = true, className, imgClassName, alt = '',
}: {
  src: string
  width?: number | null
  height?: number | null
  boxes: BoxItem[]
  hiddenClasses?: Set<string>
  showLabels?: boolean
  className?: string
  imgClassName?: string
  alt?: string
}) {
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  const w = width ?? natural?.w
  const h = height ?? natural?.h
  const stroke = w ? Math.max(1.5, w / 260) : 2
  const font = w ? Math.max(10, w / 34) : 12

  return (
    <div className={cn('relative inline-block max-w-full leading-none', className)}>
      <img
        src={src}
        alt={alt}
        loading="lazy"
        width={width ?? undefined}
        height={height ?? undefined}
        onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
        className={cn('block h-auto max-w-full', imgClassName)}
      />
      {w && h && (
        <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 h-full w-full" aria-label="Detected boxes">
          {boxes.filter((b) => !hiddenClasses?.has(b.class)).map((b, i) => {
            const [x1, y1, x2, y2] = b.xyxy
            const color = b.color ?? classColor(b.class)
            const label = b.label ?? b.class.replace(/_/g, ' ')
            return (
              <g key={i}>
                <title>{`${b.class.replace(/_/g, ' ')}${b.confidence != null ? ` · ${b.confidence.toFixed(2)}` : ''}`}</title>
                <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill={color} fillOpacity={0.08}
                  stroke={color} strokeWidth={stroke} />
                {showLabels && (
                  <text x={x1 + stroke} y={Math.max(font, y1 - stroke)} fontSize={font} fill={color}
                    stroke="white" strokeWidth={font / 6} paintOrder="stroke" fontWeight={600}>
                    {label}{b.confidence != null ? ` ${b.confidence.toFixed(2)}` : ''}
                  </text>
                )}
              </g>
            )
          })}
        </svg>
      )}
    </div>
  )
}
