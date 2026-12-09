import { Link, NavLink, Navigate, useLocation, type To } from 'react-router'
import type { ComponentProps } from 'react'

/** Links that keep the query string (product, folder, threshold) when moving between pages. */
function withSearch(to: To, search: string): To {
  if (typeof to !== 'string') return { search, ...to }
  const [path, own] = to.split('?')
  if (!own) return { pathname: path, search }
  // A link's own parameters (e.g. ?run=…) are added to the ones already in the URL
  const merged = new URLSearchParams(search)
  new URLSearchParams(own).forEach((v, k) => merged.set(k, v))
  return { pathname: path, search: `?${merged}` }
}

export function AppLink({ to, ...props }: ComponentProps<typeof Link>) {
  const { search } = useLocation()
  return <Link to={withSearch(to, search)} {...props} />
}

export function AppNavLink({ to, ...props }: ComponentProps<typeof NavLink>) {
  const { search } = useLocation()
  return <NavLink to={withSearch(to, search)} {...props} />
}

export function RedirectKeep({ to }: { to: string }) {
  const { search } = useLocation()
  return <Navigate to={{ pathname: to, search }} replace />
}
