// The orb's lattice: three nested shells of nodes, each linked to its nearest neighbours.
// Built once from a seed, so the orb looks the same every launch.

export const SHELLS = [
  { radius: 1.0, count: 560, links: 2 },
  { radius: 0.68, count: 300, links: 2 },
  { radius: 0.38, count: 120, links: 2 },
] as const

export type OrbGeometry = {
  positions: Float32Array
  /** Which shell each node belongs to: 0 is the outermost. */
  shell: Float32Array
  /** A random offset per node, 0 to 1, so pulses do not move in step. */
  phase: Float32Array
  /** Pairs of node indices. */
  edges: Uint16Array
}

function random(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296
  }
}

export function build(seed: number): OrbGeometry {
  const next = random(seed)
  const total = SHELLS.reduce((sum, shell) => sum + shell.count, 0)
  const positions = new Float32Array(total * 3)
  const shellOf = new Float32Array(total)
  const phase = new Float32Array(total)
  const starts: number[] = []

  let index = 0
  const golden = Math.PI * (3 - Math.sqrt(5))
  for (const [order, shell] of SHELLS.entries()) {
    starts.push(index)
    for (let node = 0; node < shell.count; node += 1, index += 1) {
      // A Fibonacci sphere, nudged so the lattice does not look machine-perfect.
      const height = 1 - ((node + 0.5) / shell.count) * 2
      const ring = Math.sqrt(1 - height * height)
      const angle = node * golden + (next() - 0.5) * 0.35
      const radius = shell.radius * (1 + (next() - 0.5) * 0.12)
      const tilt = height + (next() - 0.5) * 0.05
      const length = Math.hypot(Math.cos(angle) * ring, tilt, Math.sin(angle) * ring) || 1
      positions[index * 3] = (Math.cos(angle) * ring / length) * radius
      positions[index * 3 + 1] = (tilt / length) * radius
      positions[index * 3 + 2] = (Math.sin(angle) * ring / length) * radius
      shellOf[index] = order
      phase[index] = next()
    }
  }

  const distance = (a: number, b: number) => Math.hypot(
    positions[a * 3] - positions[b * 3], positions[a * 3 + 1] - positions[b * 3 + 1], positions[a * 3 + 2] - positions[b * 3 + 2],
  )
  const nearest = (from: number, start: number, end: number, wanted: number): number[] => {
    const best: { node: number; far: number }[] = []
    for (let other = start; other < end; other += 1) {
      if (other === from) continue
      const far = distance(from, other)
      if (best.length < wanted || far < best[best.length - 1].far) {
        best.push({ node: other, far })
        best.sort((left, right) => left.far - right.far)
        if (best.length > wanted) best.pop()
      }
    }
    return best.map((item) => item.node)
  }

  const seen = new Set<number>()
  const pairs: number[] = []
  const link = (a: number, b: number) => {
    const key = Math.min(a, b) * total + Math.max(a, b)
    if (a === b || seen.has(key)) return
    seen.add(key)
    pairs.push(a, b)
  }
  for (const [order, shell] of SHELLS.entries()) {
    const start = starts[order]
    const end = start + shell.count
    for (let node = start; node < end; node += 1) {
      for (const other of nearest(node, start, end, shell.links)) link(node, other)
      // Every third inner node reaches out to the shell around it, tying the layers together.
      if (order > 0 && (node - start) % 3 === 0) {
        const outer = starts[order - 1]
        for (const other of nearest(node, outer, outer + SHELLS[order - 1].count, 1)) link(node, other)
      }
    }
  }

  return { positions, shell: shellOf, phase, edges: Uint16Array.from(pairs) }
}
