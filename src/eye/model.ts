// The pixel eye, as pure data: given what JARVIS is doing, which colour goes in each of 32 by 32 cells.

export const SIZE = 32

export const INDEX = {
  clear: 0,
  lid: 1,
  white: 2,
  iris: 3,
  irisBright: 4,
  pupil: 5,
  glint: 6,
  flare: 7,
  tide: 8,
  dither: 9,
} as const

/** Colours for each index, as red, green, blue, alpha. */
export const PALETTE: [number, number, number, number][] = [
  [0, 0, 0, 0],
  [255, 154, 46, 235],
  [58, 34, 14, 225],
  [255, 154, 46, 255],
  [255, 215, 154, 255],
  [5, 7, 11, 255],
  [255, 250, 240, 255],
  [255, 75, 58, 255],
  [143, 195, 224, 255],
  [255, 154, 46, 70],
]

export type EyeInput = {
  mood: 'idle' | 'listening' | 'thinking' | 'speaking' | 'alert'
  level: number
  /** Where the eye looks: -1 is far left or up, 1 is far right or down. */
  lookX: number
  lookY: number
  /** 0 is open, 1 is fully closed. */
  blink: number
  sleepy: boolean
  time: number
}

const CENTRE = 15.5
const HALF_WIDTH = 13

function clamp(value: number, low: number, high: number): number {
  return Number.isFinite(value) ? Math.max(low, Math.min(high, value)) : 0
}

export function frame(input: EyeInput): Uint8Array {
  const pixels = new Uint8Array(SIZE * SIZE)
  const level = clamp(input.level, 0, 1)
  const blink = clamp(input.blink, 0, 1)
  const lookX = clamp(input.lookX, -1, 1)
  const lookY = clamp(input.lookY, -1, 1)

  // How far the lids are open, by mood.
  let open = 1
  if (input.mood === 'thinking') open = 0.62
  if (input.mood === 'listening') open = 1.12
  if (input.mood === 'alert') open = 1.2
  if (input.sleepy && input.mood === 'idle') open = 0.5
  const height = 7.5 * open * (1 - blink)

  const irisRadius = 5.4
  const irisX = CENTRE + lookX * 4.2
  const irisY = CENTRE + lookY * Math.min(2.2, Math.max(0, height - 3))
  let pupilRadius = 2.3
  if (input.mood === 'listening') pupilRadius = 3.1
  if (input.mood === 'alert') pupilRadius = 1.7
  if (input.mood === 'speaking') pupilRadius = 2.1 + level * 0.9
  const irisColour = input.mood === 'alert' ? INDEX.flare : input.mood === 'listening' ? INDEX.tide : INDEX.iris
  // The bright ring thickens as JARVIS speaks louder.
  const ring = input.mood === 'speaking' ? 1.1 + level * 2.6 : 1.1

  for (let y = 0; y < SIZE; y += 1) {
    for (let x = 0; x < SIZE; x += 1) {
      const dx = (x - CENTRE) / HALF_WIDTH
      if (Math.abs(dx) > 1) continue
      const curve = 1 - dx * dx
      const top = CENTRE - height * curve
      const bottom = CENTRE + height * curve * 0.85
      const index = y * SIZE + x

      if (height < 0.6) {
        // Closed: a single resting line.
        if (y === Math.round(CENTRE) && Math.abs(dx) < 0.94) pixels[index] = INDEX.lid
        continue
      }
      if (y < top - 0.5 || y > bottom + 0.5) {
        // Outside the lids. A few loose pixels soften the edge so the eye has no frame.
        const gap = y < top ? top - y : y - bottom
        if (gap < 3 && (x * 7 + y * 13 + Math.floor(input.time * 2)) % 5 === 0 && curve > 0.12) pixels[index] = INDEX.dither
        continue
      }
      if (y < top + 0.5 || y > bottom - 0.5 || Math.abs(dx) > 0.93) {
        pixels[index] = INDEX.lid
        continue
      }
      const distance = Math.hypot(x - irisX, y - irisY)
      if (distance <= pupilRadius) pixels[index] = INDEX.pupil
      else if (distance <= irisRadius) pixels[index] = distance > irisRadius - ring ? INDEX.irisBright : irisColour
      else pixels[index] = INDEX.white
    }
  }

  // One glint, up and to the left of the pupil, if that cell is part of the open eye.
  const glintX = Math.round(irisX - 1.6)
  const glintY = Math.round(irisY - 1.6)
  const glint = glintY * SIZE + glintX
  if (height >= 3 && glintX >= 0 && glintX < SIZE && glintY >= 0 && glintY < SIZE && ([INDEX.iris, INDEX.irisBright, INDEX.flare, INDEX.tide] as number[]).includes(pixels[glint])) {
    pixels[glint] = INDEX.glint
  }
  return pixels
}
