import assert from 'node:assert/strict'
import { test } from 'node:test'

import { gazeFor } from '../src/gaze.ts'

test('no face means no gaze', () => {
  assert.equal(gazeFor(null), null)
})

test('a face in the middle of the picture: the corner eye looks up and to the left', () => {
  const gaze = gazeFor({ x: 0.5, y: 0.5 })
  assert.ok(gaze.x < 0 && gaze.y < 0)
})

test('moving to your right (left in the picture) turns the eye to the right', () => {
  assert.ok(gazeFor({ x: 0.2, y: 0.5 }).x > gazeFor({ x: 0.8, y: 0.5 }).x)
})

test('standing up (higher in the picture) turns the eye up', () => {
  assert.ok(gazeFor({ x: 0.5, y: 0.1 }).y < gazeFor({ x: 0.5, y: 0.9 }).y)
})

test('the gaze stays in range for any input', () => {
  for (const look of [{ x: -5, y: 9 }, { x: 99, y: -99 }, { x: 0, y: 0 }, { x: 1, y: 1 }]) {
    const gaze = gazeFor(look)
    assert.ok(gaze.x >= -1 && gaze.x <= 1 && gaze.y >= -1 && gaze.y <= 1)
  }
})
