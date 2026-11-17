import assert from 'node:assert/strict'
import { test } from 'node:test'

import { bandColour, homePosition, sample, step } from '../src/weather/fieldMath.ts'

// 3 by 3 grid, north row first. Wind blows east in the north row and north in the south row.
const field = {
  rows: 3, cols: 3, bbox: [18.8, 72.8, 19.6, 73.2],
  u: [10, 10, 10, 0, 0, 0, 0, 0, 0],
  v: [0, 0, 0, 0, 0, 0, 10, 10, 10],
  pm25: [20, 40, 60, 30, 50, 70, 40, 60, null],
}

test('sampling hits grid points exactly and blends between them', () => {
  assert.deepEqual(sample(field, 0, 0), { u: 10, v: 0, pm25: 20 })
  assert.deepEqual(sample(field, 1, 0), { u: 10, v: 0, pm25: 60 })
  assert.deepEqual(sample(field, 0.5, 0.5), { u: 0, v: 0, pm25: 50 })
  const middle = sample(field, 0.25, 0.25)
  assert.equal(middle.u, 5)
  assert.equal(middle.pm25, 35)
})

test('missing values are filled from their neighbours, not treated as zero', () => {
  const corner = sample(field, 1, 1)
  assert.ok(corner.pm25 !== null && corner.pm25 > 50)
})

test('positions outside the map are clamped', () => {
  assert.deepEqual(sample(field, -3, 9), sample(field, 0, 1))
})

test('a particle moves with the wind: east in x, north means up', () => {
  const east = step({ x: 0.5, y: 0, age: 0 }, field, 1, () => 0.5)
  assert.ok(east.x > 0.5)
  assert.equal(east.y, 0)
  const north = step({ x: 0.5, y: 1, age: 0 }, field, 1, () => 0.5)
  assert.ok(north.y < 1)
  assert.equal(north.x, 0.5)
})

test('old or escaped particles are reborn somewhere random', () => {
  const values = [0.2, 0.7, 0.1]
  const random = () => values.shift() ?? 0.5
  const reborn = step({ x: 0.999, y: 0, age: 0 }, field, 1, random)
  assert.deepEqual([reborn.x, reborn.y, reborn.age], [0.2, 0.7, 0])
  const old = step({ x: 0.3, y: 0.3, age: 9999 }, field, 1, () => 0.4)
  assert.equal(old.age, 0)
})

test('colours follow the Indian AQI bands', () => {
  assert.notEqual(bandColour(20), bandColour(150))
  assert.equal(bandColour(10), bandColour(25))
  assert.equal(bandColour(500), bandColour(1000))
  assert.equal(bandColour(null), null)
  assert.match(bandColour(70), /^rgba\(/)
})

test('home sits where its coordinates fall on the map', () => {
  const round = (point) => ({ x: Number(point.x.toFixed(6)), y: Number(point.y.toFixed(6)) })
  assert.deepEqual(round(homePosition(field.bbox, 19.2, 73.0)), { x: 0.5, y: 0.5 })
  assert.deepEqual(round(homePosition(field.bbox, 19.6, 72.8)), { x: 0, y: 0 })
  assert.equal(homePosition(field.bbox, 25, 80), null)
})
