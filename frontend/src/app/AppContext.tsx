import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useConfig, useFolders } from '@/api/hooks'
import type { S } from '@/api/client'

/**
 * Product, input folder and confidence threshold live in the URL (?product=steel&folder=steel_pool&conf=0.4),
 * so a link, a refresh or the back button keeps them. Missing values fall back to the product's defaults.
 */
export type AppState = {
  config: S['Config']
  product: S['Product']
  domain: string
  folders: S['Folder'][]
  folder: string
  conf: number
  setProduct: (domain: string) => void
  setFolder: (folder: string) => void
  setConf: (conf: number) => void
}

const Ctx = createContext<AppState | null>(null)

export function useApp(): AppState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useApp must be used inside <AppProvider>')
  return v
}

const round2 = (n: number) => Math.round(n * 100) / 100

export function AppProvider({ children, fallback }: { children: ReactNode; fallback: ReactNode }) {
  const config = useConfig()
  const [sp, setSp] = useSearchParams()

  const products = config.data?.products
  const product = products?.find((p) => p.domain === sp.get('product')) ?? products?.[0]
  const folders = useFolders(product?.domain)

  const update = useCallback(
    (mutate: (next: URLSearchParams) => void) =>
      setSp(
        (prev) => {
          const next = new URLSearchParams(prev)
          mutate(next)
          return next
        },
        { replace: true },
      ),
    [setSp],
  )

  const setProduct = useCallback(
    (domain: string) =>
      update((n) => {
        n.set('product', domain)
        n.delete('run')
        n.delete('folder') // another product has other folders and its own suggested threshold
        n.delete('conf')
      }),
    [update],
  )
  const setFolder = useCallback((f: string) => update((n) => n.set('folder', f)), [update])
  const setConf = useCallback((c: number) => update((n) => n.set('conf', String(round2(c)))), [update])

  const value = useMemo<AppState | null>(() => {
    if (!config.data || !product || !folders.data) return null
    const wanted = sp.get('folder')
    const folder = folders.data.find((f) => f.name === wanted)?.name ?? folders.data[0]?.name ?? product.domain
    const raw = Number(sp.get('conf'))
    const conf = raw >= 0.05 && raw <= 1 ? round2(raw) : product.suggested_conf
    return {
      config: config.data, product, domain: product.domain, folders: folders.data, folder, conf,
      setProduct, setFolder, setConf,
    }
  }, [config.data, product, folders.data, sp, setProduct, setFolder, setConf])

  if (config.isError) {
    return (
      <div className="m-8 max-w-xl rounded-lg border border-defect/40 bg-defect/5 p-4 text-sm">
        <b className="text-defect">Can't reach the backend.</b> Start it with <code>./start_all.sh</code> (or{' '}
        <code>.venv/bin/uvicorn backend.main:app --port 8000</code>), then refresh.
      </div>
    )
  }
  if (!value) return <>{fallback}</>
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
