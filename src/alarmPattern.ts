// The alarm's score, kept pure so it can be tested without audio.
// A minor-key arpeggio that climbs an octave every bar, a filter that opens, and volume that rises.

export const STEP_S = 0.125 // eight notes a second
const ROOT_HZ = 220 // A3
const RIFF = [0, 3, 7, 12, 7, 3, 7, 10] // semitones: A C E A E C E G
const BARS = 4

/** Frequency of the note at a step, in hertz. Each bar climbs, then the phrase starts again. */
export function noteHz(step: number): number {
  const bar = Math.floor(step / RIFF.length) % BARS
  const semitone = RIFF[step % RIFF.length] + [0, 5, 7, 12][bar]
  return ROOT_HZ * Math.pow(2, semitone / 12)
}

/** Loudness from 0 to 1, rising from a quarter to full over twenty seconds. */
export function volumeAt(seconds: number): number {
  if (!(seconds > 0)) return 0.25
  return Math.min(1, 0.25 + (0.75 * seconds) / 20)
}

/** Filter cutoff in hertz: a slow sweep that opens wider as the alarm goes on. */
export function cutoffAt(seconds: number): number {
  const sweep = (Math.sin((2 * Math.PI * Math.max(0, seconds)) / 4) + 1) / 2
  const ceiling = 1200 + Math.min(1, Math.max(0, seconds) / 30) * 4800
  return 350 + sweep * ceiling
}

/** The steps that fall between two times, for a scheduler that looks ahead. */
export function stepsBetween(fromS: number, toS: number): number[] {
  const first = Math.max(0, Math.ceil(fromS / STEP_S - 1e-9))
  const out: number[] = []
  for (let step = first; step * STEP_S < toS; step += 1) out.push(step)
  return out
}
