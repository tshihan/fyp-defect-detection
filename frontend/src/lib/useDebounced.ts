import { useEffect, useState } from 'react'

/** The value, but only after it stopped changing for `ms` (keeps a slider from firing a request per tick). */
export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}
