import { useEffect, useRef, useState } from 'react'

/** A number that glides to each new value instead of jumping, so live readings feel calm. */
export function useTween(target: number | null, ms = 700): number | null {
  const [shown, setShown] = useState<number | null>(target)
  const from = useRef<number | null>(target)
  useEffect(() => {
    if (target === null) {
      from.current = null
      setShown(null)
      return
    }
    const start = from.current ?? target
    if (start === target) {
      setShown(target)
      return
    }
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      from.current = target
      setShown(target)
      return
    }
    const began = performance.now()
    let frame = 0
    const step = (now: number) => {
      const progress = Math.min(1, (now - began) / ms)
      const eased = 1 - Math.pow(1 - progress, 3)
      const value = start + (target - start) * eased
      from.current = value
      setShown(value)
      if (progress < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [target, ms])
  return shown
}
