export function formatDate(iso: string | null | undefined, withTime = true): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const date = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
  return withTime ? `${date}, ${d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}` : date
}

export const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`

// Box outlines per defect class. Deliberately not red/green: those colours only ever mean defect / pass.
const PALETTE = ['#2a78d6', '#e08a1e', '#8e5bd1', '#16a3a3', '#c2417a', '#7a8b1f', '#4b6584', '#b5651d']
export function classColor(name: string): string {
  let h = 0
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0
  return PALETTE[h % PALETTE.length]
}

export const prettyClass = (c: string) => c.replace(/_/g, ' ')
