import assert from 'node:assert/strict'
import { test } from 'node:test'

import { createPresence, derive } from '../src/presence.ts'

const off = { alert: false, speaking: false, listening: false, busy: false }

test('derive follows the priority order', () => {
  assert.equal(derive(off), 'idle')
  assert.equal(derive({ ...off, busy: true }), 'thinking')
  assert.equal(derive({ ...off, busy: true, listening: true }), 'listening')
  assert.equal(derive({ ...off, busy: true, listening: true, speaking: true }), 'speaking')
  assert.equal(derive({ alert: true, busy: true, listening: true, speaking: true }), 'alert')
})

test('presence notifies subscribers only on change', () => {
  const presence = createPresence()
  assert.deepEqual(presence.get(), { mood: 'idle', level: 0, note: '', attention: false, look: null })
  const seen = []
  const stop = presence.subscribe((value) => seen.push(value.mood + ':' + value.level))
  presence.set({ mood: 'thinking' })
  presence.set({ mood: 'thinking' })
  presence.set({ level: 0.5 })
  stop()
  presence.set({ mood: 'idle' })
  assert.deepEqual(seen, ['thinking:0', 'thinking:0.5'])
  assert.equal(presence.get().mood, 'idle')
})

test('level is clamped and inputs recompute the mood', () => {
  const presence = createPresence()
  presence.set({ level: 7 })
  assert.equal(presence.get().level, 1)
  presence.set({ level: -1 })
  assert.equal(presence.get().level, 0)
  presence.input({ busy: true })
  assert.equal(presence.get().mood, 'thinking')
  presence.input({ speaking: true })
  assert.equal(presence.get().mood, 'speaking')
  presence.input({ speaking: false, busy: false })
  assert.equal(presence.get().mood, 'idle')
})

test('a failing subscriber does not stop the others', () => {
  const presence = createPresence()
  const seen = []
  presence.subscribe(() => { throw new Error('boom') })
  presence.subscribe((value) => seen.push(value.mood))
  presence.set({ mood: 'alert' })
  assert.deepEqual(seen, ['alert'])
})
