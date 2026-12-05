// What the owner types is either something to say to JARVIS or a local command that starts with a colon.

export const VIEWS = ['today', 'tasks', 'goals', 'missions', 'weather', 'feeds', 'watching', 'room', 'music', 'health', 'activity', 'stats', 'observe'] as const
export type View = (typeof VIEWS)[number]

const ARGUMENTS: Record<string, readonly string[] | null> = {
  flow: null,
  engine: null,
  show: VIEWS,
  hide: null,
  approve: null,
  deny: null,
  new: null,
  off: null,
  mode: ['ask', 'plan', 'careful'],
  voice: ['on', 'off'],
}

export type Parsed =
  | { kind: 'say'; text: string }
  | { kind: 'local'; name: string; argument: string }

export function parse(input: string): Parsed {
  const text = input.trim()
  if (!text.startsWith(':')) return { kind: 'say', text }
  const [name, ...rest] = text.slice(1).toLowerCase().split(/\s+/)
  const argument = rest.join(' ')
  if (!(name in ARGUMENTS)) return { kind: 'say', text }
  const allowed = ARGUMENTS[name]
  if (allowed === null) return argument ? { kind: 'say', text } : { kind: 'local', name, argument: '' }
  return allowed.includes(argument) ? { kind: 'local', name, argument } : { kind: 'say', text }
}

/** Completions for a partly typed local command. */
export function complete(input: string): string[] {
  if (!input.startsWith(':')) return []
  const text = input.slice(1).toLowerCase()
  const space = text.indexOf(' ')
  if (space === -1) {
    return Object.keys(ARGUMENTS)
      .filter((name) => name.startsWith(text))
      .sort()
      .map((name) => ':' + name + (ARGUMENTS[name] ? ' ' : ''))
  }
  const name = text.slice(0, space)
  const allowed = ARGUMENTS[name]
  if (!allowed) return []
  const partial = text.slice(space + 1).trim()
  return [...allowed].filter((option) => option.startsWith(partial)).sort().map((option) => ':' + name + ' ' + option)
}
