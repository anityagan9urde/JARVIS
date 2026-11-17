// Maths for the air map: blending the grid, moving wind particles, colouring by air quality.
// Positions are 0 to 1 across the map: x runs west to east, y runs north to south.

export type Field = {
  rows: number
  cols: number
  /** South, west, north, east. */
  bbox: number[]
  /** Eastward wind in km/h, north row first. */
  u: number[]
  /** Northward wind in km/h. */
  v: number[]
  pm25: (number | null)[]
}

export type Particle = { x: number; y: number; age: number }

const MAX_AGE = 90
/** How far a particle moves per frame for each km/h of wind, as a share of the map. */
const SPEED = 0.00035

function clamp(value: number): number {
  return Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0))
}

/** A grid value, or the average of its neighbours when the value is missing. */
function cell(values: (number | null)[], field: Field, row: number, col: number): number | null {
  const own = values[row * field.cols + col]
  if (own !== null && own !== undefined && Number.isFinite(own)) return own
  const around: number[] = []
  for (const [dr, dc] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) {
    const r = row + dr
    const c = col + dc
    if (r < 0 || c < 0 || r >= field.rows || c >= field.cols) continue
    const value = values[r * field.cols + c]
    if (value !== null && value !== undefined && Number.isFinite(value)) around.push(value)
  }
  return around.length ? around.reduce((sum, value) => sum + value, 0) / around.length : null
}

function blend(values: (number | null)[], field: Field, x: number, y: number): number | null {
  const gx = clamp(x) * (field.cols - 1)
  const gy = clamp(y) * (field.rows - 1)
  const c0 = Math.min(Math.floor(gx), field.cols - 2)
  const r0 = Math.min(Math.floor(gy), field.rows - 2)
  const fx = gx - c0
  const fy = gy - r0
  const corners = [cell(values, field, r0, c0), cell(values, field, r0, c0 + 1), cell(values, field, r0 + 1, c0), cell(values, field, r0 + 1, c0 + 1)]
  if (corners.some((value) => value === null)) {
    const known = corners.filter((value): value is number => value !== null)
    return known.length ? known.reduce((sum, value) => sum + value, 0) / known.length : null
  }
  const [a, b, c, d] = corners as number[]
  const top = a + (b - a) * fx
  const bottom = c + (d - c) * fx
  return top + (bottom - top) * fy
}

export function sample(field: Field, x: number, y: number): { u: number; v: number; pm25: number | null } {
  return {
    u: blend(field.u, field, x, y) ?? 0,
    v: blend(field.v, field, x, y) ?? 0,
    pm25: blend(field.pm25, field, x, y),
  }
}

export function step(particle: Particle, field: Field, scale: number, random: () => number = Math.random): Particle {
  const wind = sample(field, particle.x, particle.y)
  const x = particle.x + wind.u * SPEED * scale
  const y = particle.y - wind.v * SPEED * scale
  const age = particle.age + 1
  if (age > MAX_AGE || x < 0 || x > 1 || y < 0 || y > 1) return { x: random(), y: random(), age: 0 }
  return { x, y, age }
}

// India's AQI bands for PM2.5, in micrograms per cubic metre, as colours on a dark map.
const BANDS: [number, string][] = [
  [30, 'rgba(96, 178, 120, 0.3)'],
  [60, 'rgba(190, 196, 92, 0.3)'],
  [90, 'rgba(242, 183, 102, 0.32)'],
  [120, 'rgba(240, 130, 70, 0.36)'],
  [250, 'rgba(220, 70, 60, 0.4)'],
  [Infinity, 'rgba(150, 40, 70, 0.44)'],
]

export function bandColour(pm25: number | null): string | null {
  if (pm25 === null || !Number.isFinite(pm25)) return null
  return BANDS.find(([ceiling]) => pm25 <= ceiling)?.[1] ?? BANDS[BANDS.length - 1][1]
}

export function homePosition(bbox: number[], lat: number, lon: number): { x: number; y: number } | null {
  const [south, west, north, east] = bbox
  if (lat < south || lat > north || lon < west || lon > east) return null
  return { x: (lon - west) / (east - west), y: (north - lat) / (north - south) }
}
