// How a feeling from the express tool shows on the orb and the corner eye, for a moment.

import type { Mood } from './presence'

const LOOKS: Record<string, { mood: Mood; level: number }> = {
  yes: { mood: 'speaking', level: 0.5 },
  greeting: { mood: 'speaking', level: 0.6 },
  excited: { mood: 'speaking', level: 0.9 },
  no: { mood: 'alert', level: 0.4 },
  curious: { mood: 'listening', level: 0.3 },
  thinking: { mood: 'thinking', level: 0.2 },
  sad: { mood: 'idle', level: 0.1 },
  sleepy: { mood: 'idle', level: 0.05 },
}

export function feelingMood(feeling: string): { mood: Mood; level: number } {
  return LOOKS[feeling] ?? { mood: 'idle', level: 0 }
}

export const FEELING_MS = 2600
