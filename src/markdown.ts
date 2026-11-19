// A small Markdown reader for JARVIS's replies. It returns a plain tree, never HTML,
// so nothing the model writes can inject markup or script into the page.
// Covers what local models actually write: paragraphs, lists, headings, quotes, code, bold, italics, links.

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'strong'; children: Inline[] }
  | { kind: 'em'; children: Inline[] }
  | { kind: 'code'; text: string }
  | { kind: 'link'; href: string; children: Inline[] }
  | { kind: 'break' }

export type Block =
  | { kind: 'paragraph'; children: Inline[] }
  | { kind: 'heading'; level: number; children: Inline[] }
  | { kind: 'list'; ordered: boolean; start: number; items: Inline[][] }
  | { kind: 'quote'; children: Inline[] }
  | { kind: 'code'; text: string }

const BULLET = /^\s*[-*•+]\s+(.*)$/
const NUMBER = /^\s*(\d{1,4})[.)]\s+(.*)$/
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/
const QUOTE = /^\s*>\s?(.*)$/
const FENCE = /^\s*```/

function push(parts: Inline[], text: string) {
  if (!text) return
  const last = parts.at(-1)
  if (last?.kind === 'text') last.text += text
  else parts.push({ kind: 'text', text })
}

/** Inline marks. An unmatched mark stays as plain text, which keeps half-streamed replies readable. */
export function parseInline(source: string): Inline[] {
  const parts: Inline[] = []
  let index = 0
  while (index < source.length) {
    const rest = source.slice(index)
    const char = source[index]
    if (char === '`') {
      const end = source.indexOf('`', index + 1)
      if (end > index + 1) {
        parts.push({ kind: 'code', text: source.slice(index + 1, end) })
        index = end + 1
        continue
      }
    }
    if (rest.startsWith('**') || rest.startsWith('__')) {
      const mark = rest.slice(0, 2)
      const end = source.indexOf(mark, index + 2)
      const before = source[index - 1]
      if (end > index + 2 && source[index + 2] !== ' ' && (mark === '**' || !before || !/\w/.test(before))) {
        parts.push({ kind: 'strong', children: parseInline(source.slice(index + 2, end)) })
        index = end + 2
        continue
      }
    }
    if (char === '*' || char === '_') {
      const before = source[index - 1]
      const next = source[index + 1]
      const opens = next !== undefined && next !== ' ' && next !== char && (!before || !/\w/.test(before))
      if (opens) {
        let end = index + 1
        while ((end = source.indexOf(char, end)) !== -1) {
          const after = source[end + 1]
          if (source[end - 1] !== ' ' && (after === undefined || !/\w/.test(after))) break
          end += 1
        }
        if (end > index + 1) {
          parts.push({ kind: 'em', children: parseInline(source.slice(index + 1, end)) })
          index = end + 1
          continue
        }
      }
    }
    if (char === '[') {
      const link = /^\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/.exec(rest)
      if (link) {
        parts.push({ kind: 'link', href: link[2], children: parseInline(link[1]) })
        index += link[0].length
        continue
      }
    }
    push(parts, char)
    index += 1
  }
  return parts
}

function lines(text: string[]): Inline[] {
  const parts: Inline[] = []
  text.forEach((line, position) => {
    if (position) parts.push({ kind: 'break' })
    parts.push(...parseInline(line.trim()))
  })
  return parts
}

export function parseMarkdown(source: string): Block[] {
  const input = source.replace(/\r\n?/g, '\n').split('\n')
  const blocks: Block[] = []
  let paragraph: string[] = []
  let list: { ordered: boolean; start: number; items: string[][] } | null = null
  let quote: string[] = []

  const flush = () => {
    if (paragraph.length) blocks.push({ kind: 'paragraph', children: lines(paragraph) })
    if (list) blocks.push({ kind: 'list', ordered: list.ordered, start: list.start, items: list.items.map(lines) })
    if (quote.length) blocks.push({ kind: 'quote', children: lines(quote) })
    paragraph = []
    list = null
    quote = []
  }

  for (let index = 0; index < input.length; index += 1) {
    const line = input[index]
    if (FENCE.test(line)) {
      flush()
      const code: string[] = []
      index += 1
      while (index < input.length && !FENCE.test(input[index])) code.push(input[index++])
      blocks.push({ kind: 'code', text: code.join('\n') })
      continue
    }
    if (!line.trim()) {
      flush()
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      flush()
      blocks.push({ kind: 'heading', level: heading[1].length, children: parseInline(heading[2]) })
      continue
    }
    const number = NUMBER.exec(line)
    const bullet = number ? null : BULLET.exec(line)
    if (number || bullet) {
      const ordered = Boolean(number)
      if (paragraph.length || quote.length || (list && list.ordered !== ordered)) flush()
      if (!list) list = { ordered, start: number ? Number(number[1]) : 1, items: [] }
      list.items.push([(number ? number[2] : bullet![1])])
      continue
    }
    if (list && /^\s+\S/.test(line)) {
      list.items[list.items.length - 1].push(line)
      continue
    }
    const quoted = QUOTE.exec(line)
    if (quoted) {
      if (paragraph.length || list) flush()
      quote.push(quoted[1])
      continue
    }
    if (list || quote.length) flush()
    paragraph.push(line)
  }
  flush()
  return blocks
}
