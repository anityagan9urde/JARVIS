// The corner eye, as pure data: given what JARVIS is doing, which colour goes in each of 32 by 32 cells.
// It is a square lens in a dark bezel, in the manner of a ship's computer: a hot core that glows
// out to deep red and black. The core drifts where JARVIS looks, and a shutter closes to blink.

export const SIZE = 32

/** Steps in each glow ramp, from black to white-hot. */
export const RAMP = 9

export const INDEX = {
  clear: 0,
  bezel: 1,
  rim: 2,
  glint: 3,
  /** The first of RAMP orange glow steps. */
  glow: 4,
  /** The first of RAMP red glow steps, used when something needs the owner. */
  flare: 4 + RAMP,
} as const

const ORANGE: [number, number, number][] = [
  [14, 6, 4], [42, 11, 4], [88, 22, 6], [148, 42, 8], [206, 78, 14],
  [250, 122, 26], [255, 168, 62], [255, 214, 136], [255, 246, 214],
]
const RED: [number, number, number][] = [
  [16, 4, 4], [48, 6, 6], [96, 10, 8], [156, 16, 12], [214, 30, 18],
  [255, 56, 34], [255, 104, 72], [255, 170, 140], [255, 232, 220],
]

/** Colours for each index, as red, green, blue, alpha. */
export const PALETTE: [number, number, number, number][] = [
  [0, 0, 0, 0],
  [17, 15, 17, 245],
  [78, 66, 60, 255],
  [255, 236, 214, 210],
  ...ORANGE.map(([r, g, b]) => [r, g, b, 255] as [number, number, number, number]),
  ...RED.map(([r, g, b]) => [r, g, b, 255] as [number, number, number, number]),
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
/** The bezel spans cells 1 to 30; the lens spans 5 to 26. */
const BEZEL_LOW = 1
const BEZEL_HIGH = 30
const LENS_LOW = 5
const LENS_HIGH = 26
const LENS_HALF = (LENS_HIGH - LENS_LOW + 1) / 2

function clamp(value: number, low: number, high: number): number {
  return Number.isFinite(value) ? Math.max(low, Math.min(high, value)) : 0
}

export function frame(input: EyeInput): Uint8Array {
  const pixels = new Uint8Array(SIZE * SIZE)
  const level = clamp(input.level, 0, 1)
  const blink = clamp(input.blink, 0, 1)
  const lookX = clamp(input.lookX, -1, 1)
  const lookY = clamp(input.lookY, -1, 1)
  const time = Number.isFinite(input.time) ? input.time : 0

  // How far the shutter is open, by mood: thinking letterboxes the lens, sleep half-closes it.
  let open = 1
  if (input.mood === 'thinking') open = 0.55
  if (input.sleepy && input.mood === 'idle') open = 0.5
  const shutter = LENS_HALF * open * (1 - blink)

  // The size and strength of the hot core, by mood.
  let radius = 7.5
  let strength = 0.88 + 0.12 * Math.sin(time * 1.3)
  if (input.mood === 'listening') { radius = 10; strength = 1 }
  if (input.mood === 'alert') { radius = 9; strength = 0.9 + 0.1 * Math.sin(time * 6) }
  if (input.mood === 'thinking') { radius = 6.5; strength = 0.95 }
  if (input.mood === 'speaking') { radius = 6 + level * 5; strength = 0.8 + level * 0.2 }
  const dim = input.sleepy && input.mood === 'idle' ? 0.5 : 1
  strength *= dim
  const ramp = input.mood === 'alert' ? INDEX.flare : INDEX.glow

  const coreX = CENTRE + lookX * 5
  const coreY = CENTRE + lookY * Math.min(5, Math.max(0, shutter - 2))

  for (let y = BEZEL_LOW; y <= BEZEL_HIGH; y += 1) {
    for (let x = BEZEL_LOW; x <= BEZEL_HIGH; x += 1) {
      const edgeX = x === BEZEL_LOW || x === BEZEL_HIGH
      const edgeY = y === BEZEL_LOW || y === BEZEL_HIGH
      if (edgeX && edgeY) continue // Rounded corners.
      const index = y * SIZE + x
      if (edgeX || edgeY) {
        pixels[index] = INDEX.rim
        continue
      }
      const inLens = x >= LENS_LOW && x <= LENS_HIGH && y >= LENS_LOW && y <= LENS_HIGH
      if (!inLens || Math.abs(y - CENTRE) > shutter) {
        pixels[index] = INDEX.bezel
        continue
      }
      // A squared-off distance, so the glow itself is square.
      const dx = Math.abs(x - coreX)
      const dy = Math.abs(y - coreY)
      const distance = Math.pow(dx ** 4 + dy ** 4, 0.25) / radius
      // The whole lens smoulders; the core burns white.
      const edge = Math.max(Math.abs(x - CENTRE), Math.abs(y - CENTRE)) / LENS_HALF
      let glow = (0.3 - 0.12 * edge) * dim + Math.pow(Math.max(0, 1 - distance), 1.3) * strength
      if (y % 2 === 1) glow *= 0.9 // Scanlines.
      pixels[index] = ramp + Math.min(RAMP - 1, Math.floor(clamp(glow, 0, 1) * RAMP))
    }
  }

  // A fixed reflection on the glass, upper left, while the shutter is open there.
  for (const [x, y] of [[7, 7], [8, 7], [7, 8]]) {
    if (Math.abs(y - CENTRE) <= shutter) pixels[y * SIZE + x] = INDEX.glint
  }
  return pixels
}
