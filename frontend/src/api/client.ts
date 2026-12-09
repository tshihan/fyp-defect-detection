import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type S = components['schemas']

export const api = createClient<paths>({ baseUrl: '' })

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** FastAPI errors are {detail: string} or, for validation, {detail: [{msg, loc}]}. */
function messageOf(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d: { msg?: string; loc?: unknown[] }) => `${d.loc?.slice(1).join('.') ?? ''} ${d.msg ?? ''}`.trim()).join('; ')
  }
  return `Request failed (${status})`
}

export async function unwrap<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await p
  if (!response.ok || data === undefined) throw new ApiError(messageOf(error, response.status), response.status)
  return data
}
