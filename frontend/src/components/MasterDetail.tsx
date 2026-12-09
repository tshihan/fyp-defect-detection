import type { ReactNode } from 'react'

/** A list on the left and the selected item on the right, so users don't scroll through everything. */
export function MasterDetail({ list, children }: { list: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="lg:sticky lg:top-20 lg:max-h-[calc(100vh-7rem)] lg:self-start lg:overflow-y-auto">{list}</aside>
      <section className="min-w-0">{children}</section>
    </div>
  )
}
