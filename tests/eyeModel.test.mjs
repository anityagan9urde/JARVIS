import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'

import { INDEX, RAMP, SIZE, frame } from '../src/eye/model.ts'

const { place } = createRequire(import.meta.url)('../desktop/eyePlacement.cjs')

const base = { mood: 'idle', level: 0, lookX: 0, lookY: 0, blink: 0, sleepy: false, time: 0 }
const count = (pixels, ...indices) => pixels.reduce((sum, value) => sum + (indices.includes(value) ? 1 : 0), 0)
const positions = (pixels, ...indices) => {
  const found = []
  pixels.forEach((value, index) => { if (indices.includes(value)) found.push([index % SIZE, Math.floor(index / SIZE)]) })
  return found
}
const GLOW = Array.from({ length: RAMP }, (_, step) => INDEX.glow + step)
const FLARE = Array.from({ length: RAMP }, (_, step) => INDEX.flare + step)
const LIT = [...GLOW, ...FLARE]
const HOT = [INDEX.glow + RAMP - 2, INDEX.glow + RAMP - 1, INDEX.flare + RAMP - 2, INDEX.flare + RAMP - 1]
const brightness = (pixels) => pixels.reduce((sum, value) => sum + (LIT.includes(value) ? (value - INDEX.glow) % RAMP : 0), 0)
const centre = (list) => list.reduce((sum, [x, y]) => [sum[0] + x / list.length, sum[1] + y / list.length], [0, 0])

test('a frame is a square lens in a bezel, with transparent corners', () => {
  const pixels = frame(base)
  assert.equal(pixels.length, SIZE * SIZE)
  for (const corner of [0, SIZE - 1, SIZE * (SIZE - 1), SIZE * SIZE - 1]) assert.equal(pixels[corner], INDEX.clear)
  assert.ok(count(pixels, INDEX.bezel) > 50)
  assert.ok(count(pixels, INDEX.rim) > 100)
  assert.ok(count(pixels, ...GLOW) > 300, 'the lens glows')
  assert.ok(count(pixels, ...HOT) >= 4, 'the core is white-hot')
  assert.ok(pixels.every((value) => value < INDEX.flare + RAMP))
})

test('the hot core follows the look and stays inside the lens', () => {
  for (const [lookX, lookY] of [[100, 0], [-100, 0], [0, 100], [0, -100], [50, -50], [NaN, Infinity]]) {
    const hot = positions(frame({ ...base, lookX, lookY }), ...HOT)
    assert.ok(hot.length >= 3, `core vanished for ${lookX},${lookY}`)
    for (const [x, y] of hot) assert.ok(x >= 5 && x <= 26 && y >= 5 && y <= 26, `hot pixel at ${x},${y}`)
  }
  const left = centre(positions(frame({ ...base, lookX: -1 }), ...HOT))
  const right = centre(positions(frame({ ...base, lookX: 1 }), ...HOT))
  assert.ok(right[0] - left[0] >= 6, 'looking right must move the core right')
})

test('a full blink closes the shutter', () => {
  const closed = frame({ ...base, blink: 1 })
  assert.equal(count(closed, ...LIT, INDEX.glint), 0)
  assert.ok(count(closed, INDEX.rim) > 100, 'the bezel is still drawn')
  assert.ok(count(frame({ ...base, blink: 0.5 }), ...LIT) < count(frame(base), ...LIT))
})

test('mood changes the eye', () => {
  const idle = frame(base)
  const alert = frame({ ...base, mood: 'alert' })
  const listening = frame({ ...base, mood: 'listening' })
  const thinking = frame({ ...base, mood: 'thinking' })
  assert.equal(count(idle, ...FLARE), 0)
  assert.ok(count(alert, ...FLARE) > 300, 'alert burns red')
  assert.equal(count(alert, ...GLOW), 0)
  assert.ok(count(listening, ...HOT) > count(idle, ...HOT), 'listening widens the core')
  assert.ok(count(thinking, ...LIT) < count(idle, ...LIT), 'thinking narrows the shutter')
  assert.ok(brightness(frame({ ...base, sleepy: true })) < brightness(idle), 'sleep dims the eye')
})

test('speaking brightens the core with loudness', () => {
  const quiet = frame({ ...base, mood: 'speaking', level: 0 })
  const loud = frame({ ...base, mood: 'speaking', level: 1 })
  assert.ok(brightness(loud) > brightness(quiet))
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
