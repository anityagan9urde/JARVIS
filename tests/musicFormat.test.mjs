import assert from 'node:assert/strict'
import { test } from 'node:test'

import { clockTime, moodLine, progressNow } from '../src/musicFormat.ts'

test('song times read like a player', () => {
  assert.equal(clockTime(0), '0:00')
  assert.equal(clockTime(187_400), '3:07')
  assert.equal(clockTime(3_729_000), '1:02:09')
  assert.equal(clockTime(-5), '0:00')
})

test('progress moves on while playing and stops at the end', () => {
  assert.equal(progressNow(10_000, 200_000, true, 1500), 11_500)
  assert.equal(progressNow(10_000, 200_000, false, 1500), 10_000)
  assert.equal(progressNow(199_000, 200_000, true, 5000), 200_000)
})

test('the mood music line says who is choosing', () => {
  const base = { enabled: true, running: true, choosing: true, pick: null }
  assert.match(moodLine({ ...base, enabled: false }, false), /You choose/)
  assert.match(moodLine({ ...base, choosing: false }, false), /Waiting while you choose/)
  assert.match(moodLine(base, false), /can see your face/)
  assert.equal(moodLine({ ...base, pick: { group: 'chill', reason: 'you look tired' } }, false), 'Chose chill: you look tired.')
  assert.match(moodLine({ ...base, pick: { group: 'focus', reason: 'eyes on the screen' } }, true), /low light/)
})
