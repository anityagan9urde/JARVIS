// JARVIS's presence: one shared state that the orb, the status mark and the pixel eye all draw.

export type Mood = 'idle' | 'listening' | 'thinking' | 'speaking' | 'alert'

export type PresenceInput = { alert: boolean; speaking: boolean; listening: boolean; busy: boolean }

export type Presence = {
  mood: Mood
  /** Loudness of JARVIS's voice, 0 to 1. */
  level: number
  /** A few words about what JARVIS is doing, such as the tool it is running. */
  note: string
  /** True when something is waiting for the owner, such as an approval. */
  attention: boolean
  /** Where the owner's face is, as a direction for the eye to look, or null when unseen. */
  look: { x: number; y: number } | null
}

/** The strongest signal wins: an alert over speech, speech over listening, listening over thinking. */
export function derive(input: PresenceInput): Mood {
  if (input.alert) return 'alert'
  if (input.speaking) return 'speaking'
  if (input.listening) return 'listening'
  if (input.busy) return 'thinking'
  return 'idle'
}

export function createPresence() {
  let value: Presence = { mood: 'idle', level: 0, note: '', attention: false, look: null }
  let inputs: PresenceInput = { alert: false, speaking: false, listening: false, busy: false }
  const listeners = new Set<(value: Presence) => void>()

  function set(patch: Partial<Presence>) {
    const next = { ...value, ...patch }
    next.level = Math.max(0, Math.min(1, Number.isFinite(next.level) ? next.level : 0))
    const sameLook = next.look === value.look || (next.look !== null && value.look !== null && next.look.x === value.look.x && next.look.y === value.look.y)
    if (next.mood === value.mood && next.level === value.level && next.note === value.note && next.attention === value.attention && sameLook) return
    value = next
    for (const listener of [...listeners]) {
      try {
        listener(value)
      } catch {
        // One broken renderer must not silence the others.
      }
    }
  }

  return {
    get: () => value,
    set,
    /** Update the raw signals; the mood is recomputed from all of them. */
    input(patch: Partial<PresenceInput>) {
      inputs = { ...inputs, ...patch }
      set({ mood: derive(inputs) })
    },
    subscribe(listener: (value: Presence) => void) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}

export const presence = createPresence()
