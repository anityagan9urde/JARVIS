import assert from 'node:assert/strict'
import { test } from 'node:test'

import { feelingMood } from '../src/feelings.ts'

test('every feeling the head knows has a look on screen', () => {
  for (const feeling of ['yes', 'no', 'excited', 'curious', 'thinking', 'sad', 'sleepy', 'greeting']) {
    const { mood, level } = feelingMood(feeling)
    assert.ok(['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(mood), feeling)
    assert.ok(level >= 0 && level <= 1, feeling)
  }
})

test('thinking looks thoughtful, no looks firm, and an unknown feeling stays calm', () => {
  assert.equal(feelingMood('thinking').mood, 'thinking')
  assert.equal(feelingMood('no').mood, 'alert')
  assert.deepEqual(feelingMood('juggling'), { mood: 'idle', level: 0 })
})
