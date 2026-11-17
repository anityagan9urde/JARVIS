import assert from 'node:assert/strict'
import { test } from 'node:test'

import { createConversation } from '../src/conversation.ts'

function deferred() {
  let resolve, reject
  const promise = new Promise((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

const tick = () => new Promise((resolve) => setImmediate(resolve))

function harness(overrides = {}) {
  const log = { sessions: 0, turns: [], answers: [], results: [], polls: 0 }
  const pending = []
  let poll = null
  let liveState = { busy: true, text: '', steps: [], phase: 'thinking', tool: null }
  const deps = {
    createSession: async () => { log.sessions += 1; return 'session-' + log.sessions },
    turn: (text, session, mode) => {
      log.turns.push({ text, session, mode })
      const wait = deferred()
      pending.push(wait)
      return wait.promise
    },
    live: async () => { log.polls += 1; return liveState },
    answer: async (id, approve) => { log.answers.push({ id, approve }); return { status: 'done', reply: approve ? 'Deleted.' : 'Left alone.', steps: [{ tool: 'delete_task', arguments: {}, ok: approve, summary: '' }], changed: approve, session_id: 'session-1' } },
    every: (callback) => { poll = callback; return () => { poll = null } },
    onResult: (result) => log.results.push(result.reply),
    ...overrides,
  }
  const conversation = createConversation(deps)
  return {
    conversation, log, pending,
    setLive: (value) => { liveState = value },
    pollOnce: async () => { if (poll) await poll() },
    polling: () => poll !== null,
  }
}

const done = (reply, extra = {}) => ({ status: 'done', reply, steps: [], changed: false, session_id: 'session-1', client_actions: [], ...extra })

test('send shows live progress and then the final entry', async () => {
  const h = harness()
  const states = []
  h.conversation.subscribe((state) => states.push(state.busy))
  void h.conversation.send('add a task', 'ask')
  await tick()
  let state = h.conversation.get()
  assert.equal(state.busy, true)
  assert.deepEqual(h.log.turns, [{ text: 'add a task', session: 'session-1', mode: 'ask' }])
  assert.equal(state.entries.length, 1)
  assert.equal(state.entries[0].asked, 'add a task')
  assert.equal(state.entries[0].pending, true)
  assert.ok(h.polling())

  h.setLive({ busy: true, text: 'Adding', steps: [{ tool: 'create_task', arguments: { title: 'x' }, ok: true, summary: 'Added' }], phase: 'tool', tool: 'create_task' })
  await h.pollOnce()
  state = h.conversation.get()
  assert.equal(state.liveText, 'Adding')
  assert.equal(state.phase, 'tool')
  assert.equal(state.liveSteps.length, 1)

  h.pending[0].resolve(done('Added it.', { steps: [{ tool: 'create_task', arguments: { title: 'x' }, ok: true, summary: 'Added' }], changed: true }))
  await tick()
  state = h.conversation.get()
  assert.equal(state.busy, false)
  assert.equal(state.liveText, '')
  assert.equal(h.polling(), false)
  assert.deepEqual([state.entries[0].reply, state.entries[0].pending, state.entries[0].steps.length], ['Added it.', false, 1])
  assert.deepEqual(h.log.results, ['Added it.'])
  assert.ok(states.includes(true) && states.at(-1) === false)
})

test('the session is created once and reused', async () => {
  const h = harness()
  void h.conversation.send('one', 'ask')
  await tick()
  h.pending[0].resolve(done('1'))
  await tick()
  void h.conversation.send('two', 'plan')
  await tick()
  assert.equal(h.log.sessions, 1)
  assert.deepEqual(h.log.turns[1], { text: 'two', session: 'session-1', mode: 'plan' })
})

test('a failed turn leaves an error entry and frees the conversation', async () => {
  const h = harness()
  void h.conversation.send('hello', 'ask')
  await tick()
  h.pending[0].reject(new Error('The local worker is not responding'))
  await tick()
  const state = h.conversation.get()
  assert.equal(state.busy, false)
  assert.equal(state.entries[0].error, 'The local worker is not responding')
  assert.equal(state.entries[0].pending, false)
  assert.equal(h.polling(), false)
})

test('a message typed while busy waits and is sent once', async () => {
  const h = harness()
  void h.conversation.send('first', 'ask')
  await tick()
  void h.conversation.send('second', 'ask')
  void h.conversation.send('   ', 'ask')
  await tick()
  assert.equal(h.log.turns.length, 1)
  assert.deepEqual(h.conversation.get().queued, ['second'])
  h.pending[0].resolve(done('one'))
  await tick()
  await tick()
  assert.deepEqual(h.log.turns.map((turn) => turn.text), ['first', 'second'])
  assert.deepEqual(h.conversation.get().queued, [])
  h.pending[1].resolve(done('two'))
  await tick()
  assert.deepEqual(h.conversation.get().entries.map((entry) => entry.reply), ['one', 'two'])
  assert.equal(h.log.turns.length, 2)
})

test('an approval is answered and replaces the waiting entry', async () => {
  const h = harness()
  void h.conversation.send('delete it', 'ask')
  await tick()
  h.pending[0].resolve({ status: 'needs_approval', reply: '', steps: [], changed: false, session_id: 'session-1', approval: { id: 'a1', tool: 'delete_task', arguments: { title: 'x' }, reason: 'This action needs your approval.' } })
  await tick()
  let state = h.conversation.get()
  assert.equal(state.entries[0].approval.id, 'a1')
  assert.equal(state.waiting, true)
  await h.conversation.answer(true)
  state = h.conversation.get()
  assert.deepEqual(h.log.answers, [{ id: 'a1', approve: true }])
  assert.equal(state.entries[0].approval, null)
  assert.equal(state.entries[0].reply, 'Deleted.')
  assert.equal(state.entries[0].steps.length, 1)
  assert.equal(state.waiting, false)
  await h.conversation.answer(true)
  assert.equal(h.log.answers.length, 1)
})

test('reset drops the session and the entries', async () => {
  const h = harness()
  void h.conversation.send('one', 'ask')
  await tick()
  h.pending[0].resolve(done('1'))
  await tick()
  h.conversation.reset()
  assert.deepEqual(h.conversation.get().entries, [])
  void h.conversation.send('two', 'ask')
  await tick()
  assert.equal(h.log.sessions, 2)
  assert.equal(h.log.turns[1].session, 'session-2')
})

test('a poll failure does not break the turn', async () => {
  const h = harness({ live: async () => { throw new Error('poll failed') } })
  void h.conversation.send('hello', 'ask')
  await tick()
  await h.pollOnce()
  h.pending[0].resolve(done('fine'))
  await tick()
  assert.equal(h.conversation.get().entries[0].reply, 'fine')
})

test('only the last entries are kept', async () => {
  const h = harness()
  for (let index = 0; index < 45; index += 1) {
    void h.conversation.send('m' + index, 'ask')
    await tick()
    h.pending[index].resolve(done('r' + index))
    await tick()
  }
  const entries = h.conversation.get().entries
  assert.equal(entries.length, 40)
  assert.equal(entries.at(-1).reply, 'r44')
})
