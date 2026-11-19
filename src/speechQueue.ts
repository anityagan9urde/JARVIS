// What JARVIS says aloud, one sentence at a time, and a way to stop it at once.
// Kept free of Web Audio so it can be tested: the caller supplies how to synthesise and how to play.

import { parseMarkdown, type Inline } from './markdown.ts'

const MAX_SPOKEN_CHARS = 320
const MAX_SENTENCES = 3
export const REST_ON_SCREEN = 'The rest is on screen.'

function plain(parts: Inline[]): string {
  return parts.map((part) => {
    if (part.kind === 'text' || part.kind === 'code') return part.text
    if (part.kind === 'break') return ' '
    return plain(part.children)
  }).join('')
}

function sentences(text: string): string[] {
  return (text.replace(/\s+/g, ' ').trim().match(/[^.!?]+[.!?]+["')\]]*|[^.!?]+$/g) ?? [])
    .map((sentence) => sentence.trim())
    .filter(Boolean)
}

/** The sentences to say aloud for a reply: marks removed, lists read by their item names, long replies kept brief. */
export function spokenParts(text: string): string[] {
  const out: string[] = []
  for (const block of parseMarkdown(text)) {
    if (block.kind === 'code') continue
    if (block.kind === 'list') {
      for (const item of block.items) {
        const lead = item.find((part) => part.kind === 'strong')
        const words = (lead && lead.kind === 'strong' ? plain(lead.children) : plain(item)).trim()
        if (words) out.push(/[.!?]$/.test(words) ? words : words + '.')
      }
      continue
    }
    out.push(...sentences(plain(block.children)))
  }
  const kept: string[] = []
  let length = 0
  for (const sentence of out) {
    if (kept.length >= MAX_SENTENCES || (kept.length && length + sentence.length > MAX_SPOKEN_CHARS)) {
      kept.push(REST_ON_SCREEN)
      return kept
    }
    kept.push(sentence)
    length += sentence.length
  }
  return kept
}

type Deps<Audio> = {
  synth: (text: string, signal: AbortSignal) => Promise<Audio>
  play: (audio: Audio, options: { soft?: boolean }, signal: AbortSignal) => Promise<void>
}

export function createSpeechQueue<Audio>(deps: Deps<Audio>) {
  let controller = new AbortController()
  let chain: Promise<void> = Promise.resolve()
  let active = 0
  const listeners = new Set<(speaking: boolean) => void>()

  const set = (change: number) => {
    const was = active > 0
    active = Math.max(0, active + change)
    if (was !== active > 0) for (const listener of listeners) listener(active > 0)
  }

  return {
    /** Queue a reply. Each sentence is prepared while the one before it plays. */
    say(text: string, options: { soft?: boolean; whole?: boolean } = {}): Promise<void> {
      const parts = options.whole ? sentences(text) : spokenParts(text)
      if (!parts.length) return Promise.resolve()
      const signal = controller.signal
      set(+1)
      const run = chain.then(async () => {
        let next: Promise<Audio> | null = signal.aborted ? null : deps.synth(parts[0], signal)
        for (let index = 0; index < parts.length && next && !signal.aborted; index += 1) {
          const audio = await next
          next = index + 1 < parts.length && !signal.aborted ? deps.synth(parts[index + 1], signal) : null
          next?.catch(() => undefined)
          if (signal.aborted) break
          await deps.play(audio, options, signal)
        }
      }).catch((cause) => {
        if (!signal.aborted) throw cause
      }).finally(() => set(-1))
      chain = run.catch(() => undefined)
      return run
    },
    /** Stop at once: cut the sentence playing now and drop everything waiting. */
    stop() {
      controller.abort()
      controller = new AbortController()
    },
    speaking: () => active > 0,
    subscribe(listener: (speaking: boolean) => void) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}
