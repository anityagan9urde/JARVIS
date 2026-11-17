import assert from 'node:assert/strict'
import { test } from 'node:test'

import { cutoffAt, noteHz, STEP_S, stepsBetween, volumeAt } from '../src/alarmPattern.ts'

test('the riff starts on A3 and climbs each bar', () => {
  assert.equal(noteHz(0), 220)
  assert.ok(noteHz(8) > noteHz(0))
  assert.ok(noteHz(24) > noteHz(16))
  assert.equal(noteHz(32), noteHz(0)) // the phrase repeats after four bars
})

test('every note stays in a sane range', () => {
  for (let step = 0; step < 64; step += 1) {
    const hz = noteHz(step)
    assert.ok(hz >= 200 && hz <= 1800, String(hz))
  }
})

test('volume rises to full and stays there', () => {
  assert.equal(volumeAt(0), 0.25)
  assert.ok(volumeAt(10) > volumeAt(5))
  assert.equal(volumeAt(20), 1)
  assert.equal(volumeAt(600), 1)
  assert.equal(volumeAt(Number.NaN), 0.25)
})

test('the filter sweeps and opens wider over time', () => {
  const early = Math.max(...[0, 1, 2, 3].map((s) => cutoffAt(s)))
  const late = Math.max(...[40, 41, 42, 43].map((s) => cutoffAt(s)))
  assert.ok(late > early)
  assert.ok(cutoffAt(0) >= 350)
})

test('the scheduler finds each step exactly once across windows', () => {
  const seen = [...stepsBetween(0, 0.5), ...stepsBetween(0.5, 1.3), ...stepsBetween(1.3, 2)]
  assert.deepEqual(seen, Array.from({ length: 16 }, (_, index) => index))
  assert.equal(STEP_S * 8, 1)
})
