import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'

import { INDEX, SIZE, frame } from '../src/eye/model.ts'

const { place } = createRequire(import.meta.url)('../desktop/eyePlacement.cjs')

const base = { mood: 'idle', level: 0, lookX: 0, lookY: 0, blink: 0, sleepy: false, time: 0 }
const count = (pixels, ...indices) => pixels.reduce((sum, value) => sum + (indices.includes(value) ? 1 : 0), 0)
const positions = (pixels, ...indices) => {
  const found = []
  pixels.forEach((value, index) => { if (indices.includes(value)) found.push([index % SIZE, Math.floor(index / SIZE)]) })
  return found
}
const IRIS = [INDEX.iris, INDEX.irisBright, INDEX.flare, INDEX.tide]

test('a frame is a square of palette indices with transparent corners', () => {
  const pixels = frame(base)
  assert.equal(pixels.length, SIZE * SIZE)
  for (const corner of [0, SIZE - 1, SIZE * (SIZE - 1), SIZE * SIZE - 1]) assert.equal(pixels[corner], INDEX.clear)
  assert.ok(count(pixels, ...IRIS) > 20)
  assert.ok(count(pixels, INDEX.pupil) >= 4)
  assert.ok(pixels.every((value) => value <= INDEX.dither))
})

test('the pupil stays inside the eye however far it looks', () => {
  for (const [lookX, lookY] of [[100, 0], [-100, 0], [0, 100], [0, -100], [50, -50], [NaN, Infinity]]) {
    const pixels = frame({ ...base, lookX, lookY })
    const pupil = positions(pixels, INDEX.pupil)
    assert.ok(pupil.length >= 3, `pupil vanished for ${lookX},${lookY}`)
    for (const [x, y] of pupil) {
      assert.ok(x >= 5 && x <= 26 && y >= 9 && y <= 23, `pupil pixel at ${x},${y} for look ${lookX},${lookY}`)
    }
  }
  const left = positions(frame({ ...base, lookX: -1 }), INDEX.pupil)
  const right = positions(frame({ ...base, lookX: 1 }), INDEX.pupil)
  const mean = (list) => list.reduce((sum, [x]) => sum + x, 0) / list.length
  assert.ok(mean(right) - mean(left) >= 4, 'looking right must move the pupil right')
})

test('a full blink leaves no iris or pupil', () => {
  const closed = frame({ ...base, blink: 1 })
  assert.equal(count(closed, ...IRIS, INDEX.pupil), 0)
  assert.ok(count(closed, INDEX.lid) > 8, 'the closed lid is still drawn')
  const half = frame({ ...base, blink: 0.5 })
  assert.ok(count(half, ...IRIS) < count(frame(base), ...IRIS))
})

test('mood changes the eye', () => {
  const idle = frame(base)
  const alert = frame({ ...base, mood: 'alert' })
  const listening = frame({ ...base, mood: 'listening' })
  const thinking = frame({ ...base, mood: 'thinking' })
  assert.equal(count(idle, INDEX.flare), 0)
  assert.ok(count(alert, INDEX.flare) > 10)
  assert.ok(count(listening, INDEX.tide) > 10)
  assert.ok(count(listening, INDEX.pupil) > count(idle, INDEX.pupil), 'listening dilates the pupil')
  assert.ok(count(thinking, INDEX.white, INDEX.iris, INDEX.irisBright, INDEX.pupil) < count(idle, INDEX.white, INDEX.iris, INDEX.irisBright, INDEX.pupil), 'thinking narrows the eye')
  const sleepy = frame({ ...base, sleepy: true })
  assert.ok(count(sleepy, ...IRIS) < count(idle, ...IRIS))
})

test('speaking brightens the iris with loudness', () => {
  const quiet = frame({ ...base, mood: 'speaking', level: 0 })
  const loud = frame({ ...base, mood: 'speaking', level: 1 })
  assert.ok(count(loud, INDEX.irisBright) > count(quiet, INDEX.irisBright))
})

test('the same input gives the same frame', () => {
  assert.deepEqual(Array.from(frame({ ...base, time: 3.2 })), Array.from(frame({ ...base, time: 3.2 })))
})

test('the eye sits inside the work area, bottom right', () => {
  const size = { width: 132, height: 132 }
  assert.deepEqual(place({ x: 0, y: 0, width: 1920, height: 1040 }, size, 18), { x: 1770, y: 890 })
  assert.deepEqual(place({ x: -1280, y: 40, width: 1280, height: 984 }, size, 18), { x: -150, y: 874 })
  assert.deepEqual(place({ x: 100, y: 50, width: 120, height: 100 }, size, 18), { x: 100, y: 50 })
  const odd = place({ x: 0.5, y: 0, width: 1707.5, height: 919.2 }, size, 18)
  assert.ok(Number.isInteger(odd.x) && Number.isInteger(odd.y))
})
