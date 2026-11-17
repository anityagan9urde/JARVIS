import assert from 'node:assert/strict'
import { test } from 'node:test'

import { SHELLS, build } from '../src/orb/geometry.ts'

const orb = build(7)
const count = orb.positions.length / 3

test('node counts match the shells', () => {
  assert.equal(count, SHELLS.reduce((sum, shell) => sum + shell.count, 0))
  assert.equal(orb.shell.length, count)
  assert.equal(orb.phase.length, count)
  assert.ok(count < 65536, 'indices must fit in 16 bits')
})

test('every node sits on its shell', () => {
  let index = 0
  for (const [order, shell] of SHELLS.entries()) {
    for (let node = 0; node < shell.count; node += 1, index += 1) {
      const [x, y, z] = orb.positions.slice(index * 3, index * 3 + 3)
      const radius = Math.hypot(x, y, z)
      assert.ok(Math.abs(radius - shell.radius) <= shell.radius * 0.09, `node ${index} radius ${radius}`)
      assert.equal(orb.shell[index], order)
      assert.ok(orb.phase[index] >= 0 && orb.phase[index] < 1)
    }
  }
})

test('edges are valid, never self-links, never repeated', () => {
  assert.equal(orb.edges.length % 2, 0)
  assert.ok(orb.edges.length / 2 >= count, 'the lattice should be well connected')
  const seen = new Set()
  for (let edge = 0; edge < orb.edges.length; edge += 2) {
    const [a, b] = [orb.edges[edge], orb.edges[edge + 1]]
    assert.ok(a < count && b < count)
    assert.notEqual(a, b)
    const key = Math.min(a, b) * count + Math.max(a, b)
    assert.ok(!seen.has(key), `duplicate edge ${a}-${b}`)
    seen.add(key)
  }
})

test('edges are short: neighbours, not chords across the orb', () => {
  for (let edge = 0; edge < orb.edges.length; edge += 2) {
    const a = orb.positions.slice(orb.edges[edge] * 3, orb.edges[edge] * 3 + 3)
    const b = orb.positions.slice(orb.edges[edge + 1] * 3, orb.edges[edge + 1] * 3 + 3)
    assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 0.6)
  }
})

test('the same seed gives the same orb, another seed a different one', () => {
  const again = build(7)
  assert.deepEqual(Array.from(again.positions), Array.from(orb.positions))
  assert.deepEqual(Array.from(again.edges), Array.from(orb.edges))
  assert.notDeepEqual(Array.from(build(8).positions), Array.from(orb.positions))
})
