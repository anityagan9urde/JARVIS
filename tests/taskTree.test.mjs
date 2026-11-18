import assert from 'node:assert/strict'
import { test } from 'node:test'

import { nextStep, stepProgress, taskTree } from '../src/taskTree.ts'

const task = (id, extra = {}) => ({ id, parent_id: null, title: id, status: 'open', created_at: '2026-11-18T10:00:0' + id.length + 'Z', ...extra })

test('steps nest under their task in the order they were added', () => {
  const tasks = [task('job'), task('b-step', { parent_id: 'job', created_at: '2026-11-18T11:00:00Z' }), task('a-step', { parent_id: 'job', created_at: '2026-11-18T10:30:00Z' }), task('other')]
  const tree = taskTree(tasks, tasks)
  assert.deepEqual(tree.map((node) => node.task.id), ['job', 'other'])
  assert.deepEqual(tree[0].steps.map((step) => step.id), ['a-step', 'b-step'])
})

test('a step whose task is not in the list stands on its own', () => {
  const all = [task('parent', { status: 'done' }), task('step', { parent_id: 'parent' })]
  const open = all.filter((item) => item.status === 'open')
  assert.deepEqual(taskTree(open, all).map((node) => node.task.id), ['step'])
})

test('progress counts finished steps', () => {
  const steps = [task('a', { status: 'done' }), task('b'), task('c')]
  assert.equal(stepProgress(steps), '1 of 3 steps done')
  assert.equal(stepProgress([]), '')
  assert.equal(nextStep(steps)?.id, 'b')
  assert.equal(nextStep([task('x', { status: 'done' })]), undefined)
})
