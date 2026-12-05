import assert from 'node:assert/strict'
import { test } from 'node:test'

import { createSpeechQueue, spokenParts } from '../src/speechQueue.ts'

function fakes() {
  const log = []
  const playing = []
  const deps = {
    async synth(text, signal) {
      log.push('synth ' + text)
      await new Promise((resolve) => setTimeout(resolve, 5))
      if (signal.aborted) throw new Error('aborted')
      return text
    },
    play(audio, options, signal) {
      log.push('play ' + audio)
      return new Promise((resolve) => {
        const done = () => { log.push('end ' + audio); resolve() }
        const timer = setTimeout(done, 30)
        playing.push(audio)
        signal.addEventListener('abort', () => { clearTimeout(timer); log.push('cut ' + audio); resolve() })
      })
    },
  }
  return { log, deps, playing }
}

test('a reply is spoken sentence by sentence, in order', async () => {
  const { log, deps } = fakes()
  const queue = createSpeechQueue(deps)
  await queue.say('First thing. Second thing.')
  assert.deepEqual(log.filter((line) => line.startsWith('play')), ['play First thing.', 'play Second thing.'])
})

test('stop cuts the current sentence and drops the rest', async () => {
  const { log, deps } = fakes()
  const queue = createSpeechQueue(deps)
  const spoken = queue.say('One. Two. Three.')
  await new Promise((resolve) => setTimeout(resolve, 15))
  assert.equal(queue.speaking(), true)
  queue.stop()
  await spoken
  assert.ok(log.includes('cut One.'))
  assert.ok(!log.some((line) => line.startsWith('play Two') || line.startsWith('play Three')))
  assert.equal(queue.speaking(), false)
})

test('stop also drops replies that were waiting their turn', async () => {
  const { log, deps } = fakes()
  const queue = createSpeechQueue(deps)
  const first = queue.say('Alpha.')
  const second = queue.say('Beta.')
  await new Promise((resolve) => setTimeout(resolve, 10))
  queue.stop()
  await Promise.all([first, second])
  assert.ok(!log.includes('play Beta.'))
})

test('speaking works again after a stop', async () => {
  const { log, deps } = fakes()
  const queue = createSpeechQueue(deps)
  const cut = queue.say('Old.')
  queue.stop()
  await cut
  await queue.say('New.')
  assert.ok(log.includes('end New.'))
})

test('listeners hear when speech starts and stops', async () => {
  const { deps } = fakes()
  const queue = createSpeechQueue(deps)
  const states = []
  queue.subscribe((speaking) => states.push(speaking))
  await queue.say('Hello.')
  assert.deepEqual(states, [true, false])
})

test('long replies are spoken in brief, with a pointer to the screen', () => {
  const long = 'Here is the plan. First we update the resume. Then we list companies. After that we practise interviews. Finally we apply widely and follow up every week.'
  const parts = spokenParts(long)
  assert.ok(parts.length <= 4, parts.join(' | '))
  assert.equal(parts.at(-1), 'The rest is on screen.')
  assert.equal(parts[0], 'Here is the plan.')
})

test('short replies are spoken whole, without marks', () => {
  assert.deepEqual(spokenParts('**Done.** I added it to your list.'), ['Done.', 'I added it to your list.'])
})

test('lists are read as their item names', () => {
  const parts = spokenParts('Steps:\n1. **Update the resume** (tailor it)\n2. **List companies**')
  assert.ok(parts.join(' ').includes('Update the resume'))
  assert.ok(!parts.join(' ').includes('tailor it'))
  assert.ok(!parts.join(' ').includes('**'))
})

test('nothing to say means nothing is spoken', () => {
  assert.deepEqual(spokenParts('   '), [])
})
