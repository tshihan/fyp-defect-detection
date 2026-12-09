import { Link, NavLink, Navigate, useLocation, type To } from 'react-router'
import type { ComponentProps } from 'react'

/** Links that keep the query string (product, folder, threshold) when moving between pages. */
function withSearch(to: To, search: string): To {
  if (typeof to !== 'string') return { search, ...to }
  const [path, own] = to.split('?')
  return { pathname: path, search: own ? `?${own}` : search }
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
