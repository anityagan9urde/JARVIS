import { useEffect, useRef, useState } from 'react'

import { api } from '../api'
import type { RoomStatus } from '../types'

const FEELINGS: [string, string][] = [
  ['greeting', 'Greet'], ['yes', 'Nod'], ['no', 'Shake'], ['curious', 'Curious'], ['thinking', 'Think'], ['excited', 'Excited'], ['sad', 'Droop'],
]
const PAD: [string, number, number][] = [['Up', 0, 0.45], ['Left', -0.45, 0], ['Right', 0.45, 0], ['Down', 0, -0.45]]

function Setup({ status, onSaved }: { status: RoomStatus; onSaved: (next: RoomStatus) => void }) {
  const [host, setHost] = useState(status.host ?? '')
  const [username, setUsername] = useState(status.username ?? '')
  const [password, setPassword] = useState('')
  const [found, setFound] = useState<{ host: string; ready: boolean }[] | null>(null)
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')

  // The address box starts empty: look for the camera straight away and fill it in if exactly one is found.
  const searched = useRef(false)
  useEffect(() => {
    if (searched.current || status.host) return
    searched.current = true
    void search()
  }, [])

  const missing = !host.trim() ? 'the camera address' : !username.trim() ? 'the account name' : (!password && !status.has_password) ? 'the password' : ''

  async function search() {
    setBusy('search')
    setNote('')
    try {
      const result = await api.roomSearch()
      setFound(result.cameras)
      if (result.cameras.length === 1) setHost(result.cameras[0].host)
    } catch (cause) {
      setNote(cause instanceof Error ? cause.message : 'The search failed.')
    } finally {
      setBusy('')
    }
  }

  async function save() {
    setBusy('save')
    setNote('')
    try {
      const next = await api.roomSettings({ host, username, ...(password ? { password } : {}) })
      onSaved(next)
      const tested = await api.roomTest()
      setNote(tested.detail)
      if (tested.ok) {
        setPassword('')
        onSaved(await api.room())
      }
    } catch (cause) {
      setNote(cause instanceof Error ? cause.message : 'That did not work.')
    } finally {
      setBusy('')
    }
  }

  return (
    <section className="room-setup">
      <ol className="room-steps">
        <li><span className="row-title">Make a Camera Account in the Tapo app.</span>
          <span className="view-note">Open the camera, then the gear, Advanced Settings, Camera Account. Use only letters and numbers in the password: Tapo cameras reject some symbols.</span></li>
        <li><span className="row-title">Find the camera on your network.</span>
          <span className="observe-actions"><button className="plain-action" disabled={Boolean(busy)} onClick={() => void search()}>{busy === 'search' ? 'Looking' : 'Find my camera'}</button>
            {busy === 'search' && <span className="view-note">Looking on your home network.</span>}
            {found && (found.length ? found.map((camera) => (
              <button key={camera.host} className="plain-action" aria-pressed={host === camera.host} onClick={() => setHost(camera.host)}>
                {camera.host} {camera.ready ? '(ready)' : '(needs the Camera Account)'}
              </button>
            )) : <span className="view-note">No Tapo camera found on this network.</span>)}
          </span></li>
        <li><span className="row-title">Enter the Camera Account.</span>
          <form className="room-form" onSubmit={(event) => { event.preventDefault(); void save() }}>
            <label>Camera address<input value={host} onChange={(event) => setHost(event.target.value)} placeholder="192.168.1.13" inputMode="decimal" /></label>
            <label>Account name<input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" /></label>
            <label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)}
              placeholder={status.has_password ? 'Saved. Type to change it' : ''} autoComplete="new-password" /></label>
            <button type="submit" className="plain-action" disabled={Boolean(missing) || Boolean(busy)}>
              {busy === 'save' ? 'Connecting' : 'Save and connect'}
            </button>
          </form>
          {missing && !busy && <span className="view-note">Fill in {missing} to connect.</span>}
          {status.password_warning && <span className="view-note">{status.password_warning}</span>}</li>
        <li><span className="row-title">Keep it off the internet.</span>
          <span className="view-note">In your router, block internet access for the camera's address, or put it on a guest network that cannot reach your computer except through JARVIS. JARVIS only ever talks to it on your home network. The Tapo app's remote view stops working while it is blocked.</span></li>
      </ol>
      {note && <p className="view-note" role="status">{note}</p>}
    </section>
  )
}

export function Room() {
  const [status, setStatus] = useState<RoomStatus | null>(null)
  const [frame, setFrame] = useState('')
  const [viewName, setViewName] = useState('')
  const [note, setNote] = useState('')
  const [editing, setEditing] = useState(false)
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')

  const load = () => { void api.room().then(setStatus).catch(() => undefined) }
  useEffect(() => {
    load()
    const timer = window.setInterval(load, 4000)
    return () => window.clearInterval(timer)
  }, [])

  async function act(work: () => Promise<unknown>, done?: string) {
    setNote('')
    try {
      const result = await work()
      if (result && typeof result === 'object' && 'configured' in (result as object)) setStatus(result as RoomStatus)
      else load()
      if (done) setNote(done)
    } catch (cause) {
      setNote(cause instanceof Error ? cause.message : 'That did not work.')
    }
  }

  if (!status) return <div className="view"><h2>Room camera</h2><p className="empty">Checking.</p></div>
  const watching = status.watching.running && !status.watching.paused

  return (
    <div className="view room">
      <h2>Room camera</h2>
      <p className="view-note">Your Tapo camera as JARVIS's second eye and its head. Video and movement stay on your home network. Frames stay in memory.</p>

      {(!status.configured || editing) ? (
        <Setup status={status} onSaved={(next) => { setStatus(next); if (next.configured) setEditing(false) }} />
      ) : (
        <>
          <p className="observe-actions">
            <span className={watching ? 'watch-state' : 'view-note'} data-live={watching ? 'yes' : 'no'}>{watching ? 'Watching the room.' : 'Not watching the room.'}</span>
            <button className="plain-action" onClick={() => void act(() => api.roomWatch(!status.watching.running))}>{status.watching.running ? 'Stop' : 'Start watching'}</button>
            {watching && <button className="plain-action" onClick={() => void act(async () => setFrame((await api.roomFrame()).image))}>Show me one picture</button>}
            <button className="plain-action" onClick={() => setEditing(true)}>Change the camera</button>
          </p>
          {frame && <><img className="capture" src={frame} alt="What the room camera sees right now" /><p><button className="plain-action" onClick={() => setFrame('')}>Discard it</button></p></>}

          {status.locked ? (
            <>
              <h3>Locked in place</h3>
              <p className="view-note">This camera is fixed where it points. JARVIS never turns it: steering, views, body language and personality are switched off. It only watches.</p>
            </>
          ) : (<>
          <h3>Steer</h3>
          <div className="room-pad" role="group" aria-label="Turn the camera">
            {PAD.map(([label, pan, tilt]) => (
              <button key={label} className={'pad-' + label.toLowerCase()} onClick={() => void act(() => api.roomMove(pan, tilt, 0.4))}>{label}</button>
            ))}
          </div>

          <h3>Views</h3>
          <p className="view-note">Point the camera, then save the view. Desk and window are the ones its personality uses.</p>
          <p className="observe-actions">
            {status.views.map((name) => (
              <span key={name} className="room-view">
                <button className="plain-action" aria-pressed={status.looking_at === name} onClick={() => void act(() => api.roomGoView(name))}>{name}</button>
                <button className="plain-action quiet" aria-label={'Forget the ' + name + ' view'} onClick={() => void act(() => api.roomDeleteView(name))}>forget</button>
              </span>
            ))}
            {!status.views.includes('desk') && <button className="plain-action" onClick={() => void act(() => api.roomSaveView('desk'), 'Saved the desk view.')}>Save this as desk</button>}
            {!status.views.includes('window') && <button className="plain-action" onClick={() => void act(() => api.roomSaveView('window'), 'Saved the window view.')}>Save this as window</button>}
          </p>
          <form className="add-line" onSubmit={(event) => { event.preventDefault(); if (viewName.trim()) void act(() => api.roomSaveView(viewName.trim()), 'Saved.').then(() => setViewName('')) }}>
            <input value={viewName} onChange={(event) => setViewName(event.target.value)} placeholder="Save this view as, say, door" maxLength={24} />
          </form>

          <h3>Body language</h3>
          <p className="chips">{FEELINGS.map(([feeling, label]) => <button key={feeling} onClick={() => void act(() => api.roomGesture(feeling))}>{label}</button>)}</p>

          <h3>Personality</h3>
          <p className="observe-actions">
            <button className="plain-action" aria-pressed={status.personality} onClick={() => void act(() => api.roomSettings({ personality: !status.personality }))}>
              {status.personality ? 'Turn the personality off' : 'Turn the personality on'}
            </button>
            <span className="view-note">{status.personality
              ? (status.quiet_now ? 'Quiet hours now: it stays still.' : 'When nothing is asked of it, it glances out of the window, scans the room, and turns toward movement. A health alert always brings it back to you.')
              : 'It moves only when asked.'}</span>
          </p>
          <p className="observe-actions">
            <span className="view-note">Quiet from {status.quiet?.start ?? 'never'} to {status.quiet?.end ?? ''}.</span>
            <label className="inline-select">from <input type="time" value={start} onChange={(event) => setStart(event.target.value)} /></label>
            <label className="inline-select">to <input type="time" value={end} onChange={(event) => setEnd(event.target.value)} /></label>
            <button className="plain-action" disabled={!start || !end} onClick={() => void act(() => api.roomSettings({ quiet: { start, end } }), 'Quiet hours saved.')}>Save</button>
          </p>
          {status.last_action && <p className="view-note">Last move: {status.last_action}. {status.moves_left} moves left this minute.</p>}
          </>)}

          {status.notes.length > 0 && (
            <>
              <h3>What it noticed</h3>
              <ul className="health-events">
                {status.notes.slice().reverse().map((item) => (
                  <li key={item.at + item.text} className="row-meta"><span>{item.at.slice(11, 16)}</span><span>{item.text}</span></li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {note && <p className="view-note" role="status">{note}</p>}
    </div>
  )
}
