// Small helpers for showing dates and values.

export function dateLabel(value: string | null, withTime = true): string {
  if (!value) return 'no date'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return date.toLocaleString('en-IN', withTime
    ? { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' })
}

export function clockLabel(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? '' : date.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
}

export function datetimeInput(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

export function nextHourInput(): string {
  const date = new Date()
  date.setHours(date.getHours() + 1, 0, 0, 0)
  return datetimeInput(date.toISOString())
}

export function greeting(): string {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

export function priorityLabel(value: number): string {
  return value === 1 ? 'high' : value === 2 ? 'normal' : 'low'
}

export function missionKind(kind: string): string {
  return kind === 'briefing' ? 'briefing' : kind === 'codex' ? 'Codex job' : 'task review'
}

export function gigabytes(megabytes: number): string {
  return (megabytes / 1024).toFixed(1)
}

/** Arguments of a tool call as a short readable phrase. */
export function describeArguments(value: Record<string, unknown>): string {
  return Object.entries(value)
    .map(([key, item]) => key + ' ' + (typeof item === 'string' ? item : JSON.stringify(item)))
    .join(', ')
}

/** Text fit for speaking aloud: no Markdown marks, no list bullets. */
export function speakable(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/[*_`#>]+/g, '')
    .replace(/^\s*[-•]\s+/gm, '')
    .replace(/\[(.*?)\]\(.*?\)/g, '$1')
    .replace(/\s+/g, ' ')
    .trim()
}
