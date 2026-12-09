import { useApp } from './AppContext'

export function Placeholder({ name }: { name: string }) {
  const app = useApp()
  return <div data-testid="placeholder">{name} · {app.domain} · {app.folder} · {app.conf}</div>
}
