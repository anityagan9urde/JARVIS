import assert from 'node:assert/strict'
import { test } from 'node:test'

import { parseInline, parseMarkdown } from '../src/markdown.ts'

test('the reply from the screenshot: a numbered list with bold names', () => {
  const blocks = parseMarkdown([
    'Here are some steps we could add:',
    '',
    '1.  **Resume & Portfolio Update** (Tailoring it for high-paying roles)',
    '2.  **Target Company List** (Identifying firms that offer that bracket)',
    '',
    'Would you like me to add these?',
  ].join('\n'))
  assert.deepEqual(blocks.map((block) => block.kind), ['paragraph', 'list', 'paragraph'])
  const list = blocks[1]
  assert.equal(list.ordered, true)
  assert.equal(list.start, 1)
  assert.equal(list.items.length, 2)
  assert.deepEqual(list.items[0][0], { kind: 'strong', children: [{ kind: 'text', text: 'Resume & Portfolio Update' }] })
  assert.deepEqual(list.items[0][1], { kind: 'text', text: ' (Tailoring it for high-paying roles)' })
})

test('bullets, headings, quotes and code blocks', () => {
  const blocks = parseMarkdown('## Plan\n- one\n* two\n• three\n> careful\n```\nnpm run build\n```')
  assert.deepEqual(blocks.map((block) => block.kind), ['heading', 'list', 'quote', 'code'])
  assert.equal(blocks[0].level, 2)
  assert.equal(blocks[1].ordered, false)
  assert.equal(blocks[1].items.length, 3)
  assert.equal(blocks[3].text, 'npm run build')
})

test('an indented line continues the list item above it', () => {
  const [list] = parseMarkdown('1. First\n   still the first\n2. Second')
  assert.equal(list.items.length, 2)
  assert.ok(list.items[0].some((part) => part.kind === 'break'))
})

test('inline marks', () => {
  assert.deepEqual(parseInline('a *b* `c` __d__'), [
    { kind: 'text', text: 'a ' }, { kind: 'em', children: [{ kind: 'text', text: 'b' }] }, { kind: 'text', text: ' ' },
    { kind: 'code', text: 'c' }, { kind: 'text', text: ' ' }, { kind: 'strong', children: [{ kind: 'text', text: 'd' }] },
  ])
})

test('snake_case words and lone stars stay as they are', () => {
  assert.deepEqual(parseInline('call list_tasks_now and 3 * 4'), [{ kind: 'text', text: 'call list_tasks_now and 3 * 4' }])
})

test('an unfinished mark while streaming shows as plain text', () => {
  assert.deepEqual(parseInline('this is **half'), [{ kind: 'text', text: 'this is **half' }])
})

test('only web links become links', () => {
  const [link] = parseInline('[docs](https://example.com/a)')
  assert.equal(link.kind, 'link')
  assert.equal(link.href, 'https://example.com/a')
  assert.deepEqual(parseInline('[bad](javascript:alert(1))'), [{ kind: 'text', text: '[bad](javascript:alert(1))' }])
})

test('html is never interpreted', () => {
  assert.deepEqual(parseInline('<img src=x onerror=alert(1)>'), [{ kind: 'text', text: '<img src=x onerror=alert(1)>' }])
})

test('single line breaks inside a paragraph are kept', () => {
  const [paragraph] = parseMarkdown('line one\nline two')
  assert.deepEqual(paragraph.children.map((part) => part.kind), ['text', 'break', 'text'])
})
