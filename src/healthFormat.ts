// Small pure helpers for the Health page, kept apart so they can be tested without a browser.

export function sinceWords(seconds: number): string {
  if (seconds < 5) return 'just now'
  if (seconds < 60) return 'under a minute'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return minutes + ' min'
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return hours + ' h' + (rest ? ' ' + rest + ' min' : '')
}

/** An SVG path for the heart-rate sparkline. History is [seconds before now, bpm], oldest first. */
export function sparkPath(history: [number, number][], width: number, height: number, spanS = 180): string {
  if (history.length < 2) return ''
  const values = history.map(([, bpm]) => bpm)
  const low = Math.min(...values) - 3
  const high = Math.max(...values) + 3
  const range = Math.max(high - low, 1)
  return history.map(([at, bpm], index) => {
    const x = Math.max(0, Math.min(width, ((at + spanS) / spanS) * width))
    const y = height - ((bpm - low) / range) * height
    return (index ? 'L' : 'M') + Math.round(x * 10) / 10 + ',' + Math.round(y * 10) / 10
  }).join('')
}

/** Seconds per beat for the heart dot. With no reading it breathes slowly instead. */
export function beatSeconds(bpm: number | null): number {
  return bpm ? Math.round((60 / bpm) * 1000) / 1000 : 2.4
}

export function measuringLeft(startedMs: number, nowMs: number, seconds: number): number {
  return Math.max(0, Math.round(seconds - (nowMs - startedMs) / 1000))
}
