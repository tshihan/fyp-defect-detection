import { Link, NavLink, Navigate, useLocation, type To } from 'react-router'
import type { ComponentProps } from 'react'

/** Links that keep the query string (product, folder, threshold) when moving between pages. */
function withSearch(to: To, search: string): To {
  const merged = new URLSearchParams(search)
  // Inspection-specific links opt in to carrying the run. Product-wide navigation starts unfiltered.
  merged.delete('run')
  if (typeof to !== 'string') return { search: merged.toString(), ...to }
  const [path, own] = to.split('?')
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
