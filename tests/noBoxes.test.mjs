// The design rule: nothing in the interface is outlined or boxed.
// This fails the build if a stylesheet draws a border, or an outline anywhere but keyboard focus.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const folder = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'styles')
const NOTHING = /^(0|none|0px)(\s*!important)?$/

export function violations(css) {
  const found = []
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, '')
  for (const rule of clean.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = rule[1].trim()
    for (const declaration of rule[2].split(';')) {
      const colon = declaration.indexOf(':')
      if (colon === -1) continue
      const property = declaration.slice(0, colon).trim().toLowerCase()
      const value = declaration.slice(colon + 1).trim().toLowerCase()
      if (property === 'border-radius' || property.endsWith('-radius')) continue
      if (/^border(-|$)/.test(property) && !NOTHING.test(value)) found.push(selector + ' { ' + property + ': ' + value + ' }')
      if (/^outline(-|$)/.test(property) && property !== 'outline-offset' && !NOTHING.test(value) && !selector.includes(':focus-visible')) {
        found.push(selector + ' { ' + property + ': ' + value + ' }')
      }
      if (property === 'box-shadow' && /inset/.test(value)) found.push(selector + ' { ' + property + ': ' + value + ' }')
    }
  }
  return found
}

test('the checker itself catches boxes and allows the exceptions', () => {
  assert.equal(violations('.a { border: 1px solid red; }').length, 1)
  assert.equal(violations('.a { border-left: 2px solid red }').length, 1)
  assert.equal(violations('.a { outline: 1px solid red }').length, 1)
  assert.equal(violations('.a { box-shadow: inset 0 0 0 1px red }').length, 1)
  assert.equal(violations('/* border: 1px */ .a { border: 0; border-radius: 4px; outline: none }').length, 0)
  assert.equal(violations(':focus-visible { outline: 2px solid blue; outline-offset: 3px }').length, 0)
})

test('no stylesheet draws a border or a box', () => {
  const files = readdirSync(folder).filter((name) => name.endsWith('.css'))
  assert.ok(files.length >= 3)
  for (const name of files) {
    assert.deepEqual(violations(readFileSync(join(folder, name), 'utf8')), [], name)
  }
})
