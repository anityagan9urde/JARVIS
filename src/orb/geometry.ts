// The orb's shape: the gyroscope. Broken rings at many tilts, each turning on its own axis,
// with dial ticks, a small hot core that swirls, and streaks breaking off one side of the rim.
// Built once from a seed, so it looks the same every launch.

export const MAX_LAYERS = 16
/** Floats per vertex: x, y, z, layer, brightness, phase, along (size for points), tip. */
export const STRIDE = 8

type Vec = [number, number, number]

export type Layer = {
  /** The axis this layer turns about. */
  axis: Vec
  /** Turns per unit of the orb's clock; the sign is the direction. */
  speed: number
  /** Where the layer's centre sits. Off centre on purpose. */
  offset: Vec
  /** How far the layer pushes outward at full loudness. */
  push: number
  /** Starting angle. */
  start: number
}

export type OrbGeometry = { lines: Float32Array; points: Float32Array; layers: Layer[] }

const TAU = Math.PI * 2
/** The hot core sits up and to the right of the outer rings. */
const CORE: Vec = [0.1, 0.12, 0.04]
/** The side the rim breaks away on: down and to the left. */
const LEAN: Vec = [-0.75, -0.55, 0.25]

function random(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

const add = (a: Vec, b: Vec): Vec => [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
const scale = (a: Vec, s: number): Vec => [a[0] * s, a[1] * s, a[2] * s]
const dot = (a: Vec, b: Vec) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: Vec, b: Vec): Vec => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
function unit(a: Vec): Vec {
  const size = Math.hypot(a[0], a[1], a[2]) || 1
  return [a[0] / size, a[1] / size, a[2] / size]
}
function basis(normal: Vec): [Vec, Vec, Vec] {
  const n = unit(normal)
  const helper: Vec = Math.abs(n[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0]
  const u = unit(cross(helper, n))
  return [u, cross(n, u), n]
}
function randomUnit(next: () => number): Vec {
  const z = next() * 2 - 1
  const angle = next() * TAU
  const ring = Math.sqrt(1 - z * z)
  return [ring * Math.cos(angle), z, ring * Math.sin(angle)]
}

class Builder {
  next: () => number
  lines: number[] = []
  points: number[] = []
  layers: Layer[] = []

  constructor(seed: number) {
    this.next = random(seed)
  }

  layer(options: Partial<Layer> = {}): number {
    if (this.layers.length >= MAX_LAYERS) throw new Error('Too many orb layers')
    this.layers.push({
      axis: unit(options.axis ?? randomUnit(this.next)),
      speed: options.speed ?? (this.next() - 0.5) * 0.5,
      offset: options.offset ?? [0, 0, 0],
      push: options.push ?? 0.12,
      start: this.next() * TAU,
    })
    return this.layers.length - 1
  }

  private vertex(list: number[], p: Vec, layer: number, bright: number, phase: number, along: number, tip: number) {
    list.push(p[0], p[1], p[2], layer, Math.max(0, Math.min(2, bright)), phase, along, tip)
  }

  segment(a: Vec, b: Vec, layer: number, bright: number, phase: number, alongA = 0, alongB = 0, tipA = 0, tipB = 0) {
    this.vertex(this.lines, a, layer, bright, phase, alongA, tipA)
    this.vertex(this.lines, b, layer, bright, phase, alongB, tipB)
  }

  polyline(points: Vec[], layer: number, bright: number, phase: number, fade = 0) {
    for (let index = 0; index < points.length - 1; index += 1) {
      const t0 = index / (points.length - 1)
      const t1 = (index + 1) / (points.length - 1)
      this.vertex(this.lines, points[index], layer, bright * (1 - fade * t0), phase, t0, 0)
      this.vertex(this.lines, points[index + 1], layer, bright * (1 - fade * t1), phase, t1, 0)
    }
  }

  point(p: Vec, layer: number, bright: number, size: number) {
    this.vertex(this.points, p, layer, bright, this.next(), size, 0)
  }

  /** A ring broken into pieces, with optional dial ticks and a twin line beside it. */
  ring(options: { layer: number; radius: number; normal: Vec; pieces: number; keep: number; ticks?: number; twin?: number; bright: number }) {
    const { layer, radius, normal, pieces, keep, ticks = 0, twin = 0, bright } = options
    const next = this.next
    const [u, w] = basis(normal)
    const at = (angle: number, r: number): Vec => add(scale(u, Math.cos(angle) * r), scale(w, Math.sin(angle) * r))
    let angle = next() * TAU
    const sizes = Array.from({ length: pieces }, () => 0.3 + next())
    const total = sizes.reduce((sum, value) => sum + value, 0)
    for (const size of sizes) {
      const span = (size / total) * TAU
      if (next() < keep) {
        const from = angle + span * (0.08 + next() * 0.12)
        const to = angle + span
        const steps = Math.max(3, Math.round((to - from) * radius * 60))
        const phase = next()
        const points: Vec[] = []
        for (let step = 0; step <= steps; step += 1) points.push(at(from + ((to - from) * step) / steps, radius))
        this.polyline(points, layer, bright, phase)
        if (twin && next() < 0.7) this.polyline(points.map((p) => scale(p, 1 + twin)), layer, bright * 0.6, phase)
        if (ticks) {
          const count = Math.round((to - from) * ticks)
          for (let tick = 0; tick <= count; tick += 1) {
            const a = from + ((to - from) * tick) / Math.max(1, count)
            const reach = tick % 5 === 0 ? 0.07 : 0.035
            const along = tick / Math.max(1, count)
            this.segment(at(a, radius), at(a, radius * (1 - reach)), layer, bright * 0.75, phase, along, along)
          }
        }
      }
      angle += span
    }
  }

  /** A spiral ribbon of a few strands, fading toward its tail. */
  swirl(options: { layer: number; normal: Vec; from: number; to: number; turns: number; strands: number; bright: number }) {
    const { layer, normal, from, to, turns, strands, bright } = options
    const [u, w, n] = basis(normal)
    const start = this.next() * TAU
    const steps = Math.round(140 * Math.abs(turns))
    for (let strand = 0; strand < strands; strand += 1) {
      const points: Vec[] = []
      const offset = (strand - (strands - 1) / 2) * 0.02
      for (let step = 0; step <= steps; step += 1) {
        const t = step / steps
        const a = start + t * turns * TAU
        const r = from + (to - from) * Math.pow(t, 0.85) + offset
        points.push(add(add(scale(u, Math.cos(a) * r), scale(w, Math.sin(a) * r)), scale(n, Math.sin(t * Math.PI) * 0.08)))
      }
      this.polyline(points, layer, bright * (1 - strand * 0.12), this.next(), 0.75)
    }
  }

  core(layer: number, radius: number, count: number) {
    for (let index = 0; index < count; index += 1) {
      const r = radius * Math.pow(this.next(), 2.2)
      this.point(scale(randomUnit(this.next), r), layer, 1.6 * (1 - (r / radius) * 0.6), 1.2 + this.next() * 2.2)
    }
  }

  /** Short streaks breaking off the rim, more on one side than the other. */
  streaks(layer: number, count: number, radius: number, lean: Vec, strength: number) {
    const next = this.next
    const towards = unit(lean)
    let made = 0
    let tries = 0
    while (made < count && tries < count * 20) {
      tries += 1
      const direction = randomUnit(next)
      const weight = 1 - strength + strength * Math.max(0, (dot(direction, towards) + 0.3) / 1.3)
      if (next() > weight) continue
      const r0 = radius * (0.9 + next() * 0.12)
      const r1 = r0 + radius * (0.04 + next() * 0.22)
      this.segment(scale(direction, r0), scale(direction, r1), layer, 0.6 * (0.5 + next() * 0.6), next(), 0, 1, 0, 1)
      if (next() < 0.35) this.point(scale(direction, r1), layer, 0.6, 1.4)
      made += 1
    }
  }

  sparks(layer: number, count: number, inner: number, outer: number) {
    for (let index = 0; index < count; index += 1) {
      const r = inner + (outer - inner) * Math.pow(this.next(), 0.6)
      this.point(scale(randomUnit(this.next), r), layer, 0.6 * (0.4 + this.next() * 0.8), 1.2 * (0.6 + this.next()))
    }
  }
}

export function build(seed = 11): OrbGeometry {
  const b = new Builder(seed)
  const next = b.next
  // Nine ring layers, inner ones nearer the core and quicker to swell.
  for (let index = 0; index < 9; index += 1) {
    const radius = 0.38 + index * 0.075 + next() * 0.03
    const layer = b.layer({ speed: (next() - 0.5) * (0.9 - index * 0.06), offset: scale(CORE, 1 - index / 9), push: 0.06 + index * 0.022 })
    b.ring({
      layer, radius, normal: randomUnit(next), pieces: 6 + Math.floor(next() * 8), keep: 0.72,
      ticks: index % 3 === 0 ? 34 : 0, twin: index % 2 ? 0.018 : 0, bright: 1.05 + next() * 0.35,
    })
    if (index % 3 === 1) b.ring({ layer, radius: radius * 0.97, normal: randomUnit(next), pieces: 5, keep: 0.5, bright: 0.75 })
  }
  const inner = b.layer({ speed: 1.1, offset: CORE, push: 0.25 })
  b.swirl({ layer: inner, normal: [0.3, 1, 0.2], from: 0.03, to: 0.24, turns: 1.6, strands: 3, bright: 1.2 })
  b.core(inner, 0.12, 90)
  const rim = b.layer({ speed: 0.05, push: 0.1 })
  b.streaks(rim, 70, 1.02, LEAN, 0.75)
  b.sparks(rim, 140, 0.35, 1.05)
  return { lines: Float32Array.from(b.lines), points: Float32Array.from(b.points), layers: b.layers }
}
