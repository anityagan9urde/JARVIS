import { Fragment, type ReactNode } from 'react'

import { parseMarkdown, type Inline } from './markdown'

function inline(parts: Inline[]): ReactNode[] {
  return parts.map((part, index) => {
    switch (part.kind) {
      case 'text': return <Fragment key={index}>{part.text}</Fragment>
      case 'break': return <br key={index} />
      case 'code': return <code key={index}>{part.text}</code>
      case 'strong': return <strong key={index}>{inline(part.children)}</strong>
      case 'em': return <em key={index}>{inline(part.children)}</em>
      case 'link':
        return (
          <a key={index} href={part.href} rel="noreferrer"
            onClick={(event) => { event.preventDefault(); void window.jarvis?.openExternal?.(part.href) }}>
            {inline(part.children)}
          </a>
        )
    }
  })
}

/** A reply from JARVIS, with its Markdown shown as formatting instead of raw marks. */
export function Markdown({ text, className, children }: { text: string; className?: string; children?: ReactNode }) {
  const blocks = parseMarkdown(text)
  return (
    <div className={'md ' + (className ?? '')}>
      {blocks.map((block, index) => {
        switch (block.kind) {
          case 'paragraph': return <p key={index}>{inline(block.children)}</p>
          case 'heading': return <p key={index} className={'md-heading md-h' + Math.min(block.level, 3)}>{inline(block.children)}</p>
          case 'quote': return <blockquote key={index}>{inline(block.children)}</blockquote>
          case 'code': return <pre key={index}><code>{block.text}</code></pre>
          case 'list':
            return block.ordered
              ? <ol key={index} start={block.start}>{block.items.map((item, position) => <li key={position}>{inline(item)}</li>)}</ol>
              : <ul key={index}>{block.items.map((item, position) => <li key={position}>{inline(item)}</li>)}</ul>
        }
      })}
      {children}
    </div>
  )
}
