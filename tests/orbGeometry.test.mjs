import assert from 'node:assert/strict'
import { test } from 'node:test'

import { MAX_LAYERS, STRIDE, build } from '../src/orb/geometry.ts'

const orb = build(11)
const vertices = (data) => Array.from({ length: data.length / STRIDE }, (_, index) => data.slice(index * STRIDE, index * STRIDE + STRIDE))
const lines = vertices(orb.lines)
const points = vertices(orb.points)

test('the gyroscope has rings, a core and a rim', () => {
  assert.ok(orb.layers.length >= 10 && orb.layers.length <= MAX_LAYERS, `layers: ${orb.layers.length}`)
  assert.equal(orb.lines.length % (STRIDE * 2), 0, 'lines come in pairs of vertices')
  assert.ok(lines.length > 4000, `line vertices: ${lines.length}`)
  assert.ok(points.length > 150, `points: ${points.length}`)
  assert.ok(lines.length + points.length < 65536)
})

test('every vertex names a real layer and has sane values', () => {
  for (const [x, y, z, layer, bright, phase, along, tip] of [...lines, ...points]) {
    assert.ok(Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z))
    assert.ok(Number.isInteger(layer) && layer >= 0 && layer < orb.layers.length)
    assert.ok(bright >= 0 && bright <= 2)
    assert.ok(phase >= 0 && phase < 1)
    assert.ok(along >= 0 && along <= 4)
    assert.ok(tip === 0 || tip === 1)
  }
})

test('rings stay inside the orb; only rim streaks reach past it', () => {
  for (const [x, y, z, , , , , tip] of lines) {
    const radius = Math.hypot(x, y, z)
    assert.ok(radius <= (tip ? 1.4 : 1.12), `radius ${radius} tip ${tip}`)
  }
  assert.ok(lines.some((vertex) => vertex[7] === 1), 'there are rim streaks')
})

test('the rim streaks lean to one side, so the outline is ragged', () => {
  const tips = lines.filter((vertex) => vertex[7] === 1)
  const leftLow = tips.filter(([x, y]) => x < 0 && y < 0).length
  const rightHigh = tips.filter(([x, y]) => x > 0 && y > 0).length
  assert.ok(leftLow > rightHigh * 1.4, `left-low ${leftLow}, right-high ${rightHigh}`)
})

test('layers turn on their own axes, off centre', () => {
  for (const layer of orb.layers) {
    assert.ok(Math.abs(Math.hypot(...layer.axis) - 1) < 1e-6)
    assert.ok(Number.isFinite(layer.speed) && Number.isFinite(layer.push) && Number.isFinite(layer.start))
  }
  assert.ok(orb.layers.some((layer) => Math.hypot(...layer.offset) > 0.05), 'some layers sit off centre')
  assert.ok(new Set(orb.layers.map((layer) => layer.speed.toFixed(3))).size > orb.layers.length / 2, 'layers turn at different speeds')
})

test('the same seed gives the same orb, another seed a different one', () => {
  const again = build(11)
  assert.deepEqual(Array.from(again.lines.slice(0, 400)), Array.from(orb.lines.slice(0, 400)))
  assert.equal(again.lines.length, orb.lines.length)
  assert.notDeepEqual(Array.from(build(12).lines.slice(0, 400)), Array.from(orb.lines.slice(0, 400)))
})
