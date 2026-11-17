import { useEffect, useState, type FormEvent } from 'react'

import { api } from '../api'
import { clockLabel } from '../format'
import type { Feed } from '../types'

const REFRESH_MS = 60_000

function Snapshot({ feed, onRemove }: { feed: Feed; onRemove: () => void }) {
  const [image, setImage] = useState('')
  const [at, setAt] = useState('')
  const [problem, setProblem] = useState('')

  useEffect(() => {
    let alive = true
    const load = () => {
      if (document.hidden) return
      api.snapshot(feed.id)
        .then((value) => { if (alive) { setImage(value.image); setAt(value.at); setProblem('') } })
        .catch((cause) => { if (alive) setProblem(cause instanceof Error ? cause.message : 'The camera is unavailable.') })
    }
    load()
    const timer = window.setInterval(load, REFRESH_MS)
    return () => { alive = false; window.clearInterval(timer) }
  }, [feed.id])

  return (
    <figure className="feed">
      {image ? <img src={image} alt={'Latest picture from ' + feed.name} /> : <div className="feed-empty">{problem ? '' : 'Loading'}</div>}
      <figcaption>
        <span className="feed-name">{feed.name}</span>
        <span className="row-meta">
          {at && <span>{clockLabel(at).slice(0, 5)}</span>}
          {feed.page && <button onClick={() => void window.jarvis?.openExternal?.(feed.page as string)}>Watch live</button>}
          <button className="danger" onClick={onRemove}>Remove</button>
        </span>
        {problem && <span className="problem">{problem}</span>}
      </figcaption>
    </figure>
  )
}

export function Feeds() {
  const [feeds, setFeeds] = useState<Feed[]>([])
  const [adding, setAdding] = useState(false)
  const [problem, setProblem] = useState('')

  const load = () => { void api.feeds().then(setFeeds).catch(() => undefined) }
  useEffect(load, [])

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    try {
      await api.addFeed({
        name: String(form.get('name') || '').trim(),
        url: String(form.get('url') || '').trim(),
        page: String(form.get('page') || '').trim() || undefined,
      })
      setAdding(false)
      setProblem('')
      load()
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : 'The camera was not added.')
    }
  }

  async function remove(feed: Feed) {
    if (!window.confirm('Remove ' + feed.name + '?')) return
    await api.removeFeed(feed.id).catch(() => undefined)
    load()
  }

  return (
    <div className="view feeds">
      <h2>Area cameras</h2>
      <p className="view-note">Public cameras near home, one picture a minute. Add only cameras published for anyone to watch.</p>
      {adding ? (
        <form className="editor" onSubmit={add}>
          <label>Name<input name="name" required maxLength={80} placeholder="Eastern Express Highway at Mulund" autoFocus /></label>
          <label>Link to the camera's still picture<input name="url" required placeholder="https://example.org/camera/latest.jpg" /></label>
          <label>Link to its live page, if it has one<input name="page" placeholder="Opens in your browser" /></label>
          <div className="editor-actions"><button type="submit">Add camera</button><button type="button" onClick={() => setAdding(false)}>Cancel</button></div>
          {problem && <p className="problem" role="alert">{problem}</p>}
        </form>
      ) : <p><button className="plain-action" onClick={() => setAdding(true)}>Add a camera</button></p>}
      {feeds.length === 0 && !adding && (
        <p className="empty">No cameras yet. I found no public camera covering Mulund, so this starts empty. Your own room camera joins this wall in phase 6.</p>
      )}
      <div className="feed-wall">{feeds.map((feed) => <Snapshot key={feed.id} feed={feed} onRemove={() => void remove(feed)} />)}</div>
    </div>
  )
}
