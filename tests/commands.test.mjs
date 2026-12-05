import assert from 'node:assert/strict'
import { test } from 'node:test'

import { complete, parse } from '../src/commands.ts'

test('plain text is speech', () => {
  assert.deepEqual(parse('  add a task to buy milk '), { kind: 'say', text: 'add a task to buy milk' })
  assert.deepEqual(parse(''), { kind: 'say', text: '' })
  assert.deepEqual(parse('what does :show mean?'), { kind: 'say', text: 'what does :show mean?' })
})

test('every local command parses', () => {
  assert.deepEqual(parse(':flow'), { kind: 'local', name: 'flow', argument: '' })
  assert.deepEqual(parse(':engine'), { kind: 'local', name: 'engine', argument: '' })
  assert.deepEqual(parse(':show Tasks'), { kind: 'local', name: 'show', argument: 'tasks' })
  assert.deepEqual(parse(':hide'), { kind: 'local', name: 'hide', argument: '' })
  assert.deepEqual(parse(':approve'), { kind: 'local', name: 'approve', argument: '' })
  assert.deepEqual(parse(':deny'), { kind: 'local', name: 'deny', argument: '' })
  assert.deepEqual(parse(':new'), { kind: 'local', name: 'new', argument: '' })
  assert.deepEqual(parse(':off'), { kind: 'local', name: 'off', argument: '' })
  assert.deepEqual(parse(':mode plan'), { kind: 'local', name: 'mode', argument: 'plan' })
  assert.deepEqual(parse(':voice off'), { kind: 'local', name: 'voice', argument: 'off' })
})

test('unknown or malformed commands are speech', () => {
  assert.equal(parse(':dance').kind, 'say')
  assert.equal(parse(':show nowhere').kind, 'say')
  assert.equal(parse(':mode yolo').kind, 'say')
  assert.equal(parse(':voice maybe').kind, 'say')
  assert.equal(parse(':show').kind, 'say')
  assert.equal(parse(':').kind, 'say')
})

test('completion lists matching commands and arguments', () => {
  assert.deepEqual(complete(':e'), [':engine'])
  assert.deepEqual(complete(':sh'), [':show '])
  assert.deepEqual(complete(':show t'), [':show tasks', ':show today'])
  assert.deepEqual(complete(':mode '), [':mode ask', ':mode careful', ':mode plan'])
  assert.deepEqual(complete('hello'), [])
  assert.ok(complete(':').length >= 9)
})
