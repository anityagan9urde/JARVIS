import assert from 'node:assert/strict'
import { test } from 'node:test'

import { beatSeconds, measuringLeft, sinceWords, sparkPath } from '../src/healthFormat.ts'

test('how long a state has lasted, in plain words', () => {
  assert.equal(sinceWords(0), 'just now')
  assert.equal(sinceWords(42), 'under a minute')
  assert.equal(sinceWords(4 * 60 + 10), '4 min')
  assert.equal(sinceWords(62 * 60), '1 h 2 min')
  assert.equal(sinceWords(120 * 60), '2 h')
})

test('the sparkline spans the width and stays inside the height', () => {
  const path = sparkPath([[-180, 70], [-90, 80], [0, 75]], 300, 40)
  const points = path.slice(1).split('L').map((pair) => pair.split(',').map(Number))
  assert.equal(points.length, 3)
  assert.equal(points[0][0], 0)
  assert.equal(points[2][0], 300)
  for (const [, y] of points) assert.ok(y >= 0 && y <= 40)
  assert.ok(points[1][1] < points[0][1]) // a higher rate sits higher on the line
})

test('a flat or empty history still draws safely', () => {
  assert.equal(sparkPath([], 300, 40), '')
  const flat = sparkPath([[-10, 70], [0, 70]], 300, 40)
  assert.ok(!flat.includes('NaN'))
})

test('the heart dot beats at the heart rate', () => {
  assert.equal(beatSeconds(60), 1)
  assert.equal(beatSeconds(120), 0.5)
  assert.equal(beatSeconds(null), 2.4) // a slow breath while there is no reading
})

test('the measuring countdown', () => {
  assert.equal(measuringLeft(1000, 1000, 30), 30)
  assert.equal(measuringLeft(1000, 11_000, 30), 20)
  assert.equal(measuringLeft(1000, 99_000, 30), 0)
})
