import {
  Activity, BarChart3, ClipboardCheck, Cpu, FileText, History, Menu, Microscope, Play, RefreshCw, SearchCheck, Send,
  Truck, type LucideIcon,
} from 'lucide-react'
import { Outlet, useLocation } from 'react-router'
import { useLabelStudio, useRetrainJob } from '@/api/hooks'
import { AppLink, AppNavLink } from '@/components/AppLink'
import { Hint } from '@/components/Hint'
import { NativeSelect } from '@/components/NativeSelect'
import { Loading } from '@/components/States'
import { Slider } from '@/components/ui/slider'
import { TooltipProvider } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { AppProvider, useApp } from './AppContext'

type NavItem = { to: string; label: string; icon: LucideIcon }
const NAV: { group: string; items: NavItem[] }[] = [
  { group: 'QA workflow', items: [
    { to: '/inspect', label: 'Inspect', icon: Microscope },
    { to: '/review/queue', label: 'Review queue', icon: Send },
    { to: '/review/progress', label: 'Review progress', icon: ClipboardCheck },
  ] },
  { group: 'Records', items: [
    { to: '/audit/history', label: 'Inspection history', icon: History },
    { to: '/audit/reviews', label: 'Human review record', icon: SearchCheck },
    { to: '/audit/reports', label: 'Reports', icon: FileText },
  ] },
  { group: 'Model tools', items: [
    { to: '/audit/quality', label: 'AI quality', icon: BarChart3 },
    { to: '/review/retrain', label: 'Retrain', icon: RefreshCw },
    { to: '/inspect/conveyor', label: 'Conveyor demo', icon: Truck },
  ] },
]

function LeftNav() {
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-5 border-r bg-sidebar p-3">
      <AppLink to="/inspect" className="flex items-center gap-2 px-2 py-1.5 font-semibold">
        <span className="grid size-7 place-items-center rounded-lg bg-primary text-primary-foreground"><Activity className="size-4" /></span>
        <span className="leading-tight">Defect Detection<br /><span className="text-xs font-normal text-muted-foreground">QA workspace</span></span>
      </AppLink>
      {NAV.map((g) => (
        <div key={g.group} className="space-y-0.5">
          <div className="px-2 pb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">{g.group}</div>
          {g.items.map(({ to, label, icon: Icon }) => (
            <AppNavLink key={to} to={to} end={to === '/inspect'}
              className={({ isActive }) => cn('flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm transition-colors',
                isActive ? 'bg-primary/10 font-medium text-primary' : 'text-foreground/80 hover:bg-muted')}>
              <Icon className="size-4" /> {label}
            </AppNavLink>
          ))}
        </div>
      ))}
    </nav>
  )
}

function ContextBar() {
  const app = useApp()
  const { pathname } = useLocation()
  const ls = useLabelStudio()
  const onConveyor = pathname === '/inspect/conveyor'
  const { product, conf } = app
  const speed = product.speed

  return (
    <header className="sticky top-0 z-30 flex flex-wrap items-center gap-x-5 gap-y-2 border-b bg-background/95 px-5 py-2.5 backdrop-blur">
      <label className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">Product</span>
        <NativeSelect aria-label="Product" title={app.config.products.map((p) => `${p.label}: ${p.model_file}`).join('\n')} value={app.domain} onChange={(e) => app.setProduct(e.target.value)}>
          {app.config.products.map((p) => <option key={p.domain} value={p.domain}>{p.label}</option>)}
        </NativeSelect>
      </label>

      {onConveyor && (
        <>
          <label className="flex items-center gap-2 text-sm">
            <span className="text-muted-foreground">Input folder</span>
            <NativeSelect aria-label="Input folder" value={app.folder} onChange={(e) => app.setFolder(e.target.value)}>
              {app.folders.map((f) => <option key={f.name} value={f.name}>{f.name} ({f.images} images)</option>)}
            </NativeSelect>
          </label>
          <div className="flex items-center gap-2 text-sm">
            <span className="text-muted-foreground">Confidence</span>
            <div className="w-36 px-1">
              <Slider aria-label="Confidence threshold" min={0.05} max={1} step={0.05} value={[conf]}
                onValueChange={(v) => app.setConf(Array.isArray(v) ? v[0] : v)} />
            </div>
            <span className="w-9 tabular-nums" data-testid="conf-value">{conf.toFixed(2)}</span>
            <Hint className="text-xs text-muted-foreground"
              text={`Detections below this score are hidden. Suggested ${product.suggested_conf.toFixed(2)}: the best balance between catching defects and avoiding false alarms on validation images. For runs you plan to send to review, use 0.25 so doubtful boxes are kept.`}>
              {conf === product.suggested_conf ? 'suggested' : (
                <button type="button" className="underline decoration-dotted" onClick={() => app.setConf(product.suggested_conf)}>
                  use suggested {product.suggested_conf.toFixed(2)}
                </button>
              )}
            </Hint>
          </div>
        </>
      )}

      <div className="ml-auto flex items-center gap-4 text-sm">
        <Hint text={speed
          ? `Raw image → Label Studio confirmation, median of ${speed.images} test images on ${speed.machine} (${speed.measured_at}):\n` +
            speed.stages.map((s) => `• ${s.stage}: ${s.measured ? `${s.median_ms} ms` : 'not measured'}${s.budget_s ? ` (budget ${s.budget_s} s)` : ''}`).join('\n') +
            `\nPDF report for ${speed.pdf_report_images} images: ${speed.pdf_report_s} s.`
          : 'No benchmark recorded for this model yet.'}>
          <span className="inline-flex items-center gap-1.5 rounded-lg bg-muted px-2 py-1" data-testid="model-chip">
            <Cpu className="size-3.5" />
            <code className="text-xs">{product.model_file}</code>
            {speed && <span className="text-xs text-muted-foreground">~{speed.seconds_per_image.toFixed(2)} s/image, {speed.verdict} {speed.budget_s.toFixed(0)} s</span>}
          </span>
        </Hint>
        <a href={ls.data?.url ?? 'http://localhost:8080'} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 hover:underline"
          title={ls.data?.online ? 'Label Studio is online' : 'Label Studio is offline. Start it with ./start_all.sh'}>
          <i className={cn('size-2 rounded-full', ls.data?.online ? 'bg-pass' : 'bg-warn')} />
          Label Studio {ls.data ? (ls.data.online ? 'online' : 'offline') : '…'}
        </a>
      </div>
    </header>
  )
}

function RetrainBanner() {
  const job = useRetrainJob()
  if (job.data?.state !== 'running') return null
  return (
    <div role="status" className="flex items-center gap-2 border-b bg-warn/10 px-5 py-2 text-sm text-warn">
      <Play className="size-4" />
      <span>
        {job.data.kind_label} for {job.data.product} is running ({job.data.elapsed}). Inspection still works but may be slower.
      </span>
      <AppLink to="/review/retrain" className="ml-auto font-medium underline">View progress</AppLink>
    </div>
  )
}

export function AppShell() {
  const { pathname } = useLocation()
  return (
    <AppProvider fallback={<Loading label="Connecting to the backend…" className="p-8" />}>
      <TooltipProvider delay={200}>
        <div className="grid min-h-screen grid-cols-[15rem_minmax(0,1fr)] max-md:grid-cols-1">
          <div className="sticky top-0 h-screen overflow-y-auto max-md:hidden"><LeftNav /></div>
          <div className="min-w-0">
            <details key={pathname} className="border-b bg-sidebar md:hidden">
              <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3 text-sm font-semibold"><Menu className="size-4" /> Menu</summary>
              <LeftNav />
            </details>
            <ContextBar />
            <RetrainBanner />
            <main className="mx-auto max-w-6xl px-5 py-6"><Outlet /></main>
          </div>
        </div>
      </TooltipProvider>
    </AppProvider>
  )
}
