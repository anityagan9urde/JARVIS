import { useEffect, useState } from 'react'

import { api } from '../api'
import type { MusicStatus } from '../types'
import { usePerception } from '../useJarvis'

const STATES: [string, string][] = [
  ['focused', 'Focused'], ['deep_thought', 'Deep in thought'], ['love', 'Love or shy'], ['tired', 'Tired'], ['sleepy', 'Sleepy'],
  ['stressed', 'Stressed'], ['bored', 'Bored'], ['happy', 'Happy'], ['excited', 'Excited'], ['sad', 'Sad'],
]
const GROUPS: [string, string][] = [
  ['focus', 'Focus'], ['profound', 'Profound'], ['romantic', 'Romantic'], ['chill', 'Chill'],
  ['upbeat', 'Upbeat'], ['party', 'Party'], ['melancholy', 'Melancholy'], ['intense', 'Intense'],
]

export function Music() {
  const [status, setStatus] = useState<MusicStatus | null>(null)
  const [devices, setDevices] = useState<{ id: string; name: string; active: boolean }[]>([])
  const [picker, setPicker] = useState<'' | 'feel' | 'vibe'>('')
  const [problem, setProblem] = useState('')
  const watching = usePerception()

  const load = () => { void api.music().then(setStatus).catch(() => undefined) }
  useEffect(() => {
    load()
    const timer = window.setInterval(load, 3000)
    return () => window.clearInterval(timer)
  }, [])

  async function act(work: () => Promise<MusicStatus | unknown>) {
    setProblem('')
    try {
      const result = await work()
      if (result && typeof result === 'object' && 'enabled' in (result as object)) setStatus(result as MusicStatus)
      else load()
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : 'That did not work.')
    }
  }

  if (!status) return <div className="view"><h2>Music</h2><p className="empty">Checking.</p></div>
  const now = status.now

  return (
    <div className="view music">
      <h2>Music</h2>
      <p className="view-note">Songs from your own Spotify library, chosen for how you look right now. This is your Mood Music app, running inside JARVIS.</p>
      <p className="observe-actions">
        <button className="plain-action" onClick={() => void act(() => api.musicSettings({ enabled: !status.enabled }))}>{status.enabled ? 'Turn mood music off' : 'Turn mood music on'}</button>
        {status.running && !status.logged_in && <button className="plain-action" onClick={() => void act(() => api.musicLogin())}>Log in to Spotify</button>}
      </p>
      {status.login.state !== 'idle' && <p className="view-note">{status.login.detail}</p>}
      {status.running && watching && !watching.settings.enabled && <p className="view-note">Watching is off, so I cannot read your mood. Turn it on in the Watching view.</p>}
      {status.message && status.running && <p className={status.kind === 'ok' ? 'view-note' : 'problem'}>{status.message}</p>}

      {status.running && (
        <>
          {now ? (
            <div className="now-playing">
              <p className="now-title">{now.title}</p>
              <p className="now-artist">{now.artist}</p>
              <p className="row-meta"><span>{now.group}</span><span>{now.reason}</span></p>
            </div>
          ) : <p className="empty">Nothing chosen yet. Songs start when I can see your face.</p>}

          <p className="music-controls" role="group" aria-label="Playback">
            <button onClick={() => void act(() => api.musicControl('previous'))}>Previous</button>
            <button onClick={() => void act(() => api.musicControl('toggle'))}>{status.playing ? 'Pause' : 'Play'}</button>
            <button onClick={() => void act(() => api.musicControl('skip'))}>Next</button>
          </p>

          <p className="observe-actions">
            <span className="view-note">Choose songs to</span>
            <button className="plain-action" aria-pressed={status.mode === 'match'} onClick={() => void act(() => api.musicSettings({ mode: 'match' }))}>match my mood</button>
            <button className="plain-action" aria-pressed={status.mode === 'lift'} onClick={() => void act(() => api.musicSettings({ mode: 'lift' }))}>lift my mood</button>
            <button className="plain-action" onClick={() => void act(() => api.musicControl(status.auto ? 'auto_off' : 'auto_on'))}>{status.auto ? 'Stop choosing songs for me' : 'Choose songs for me again'}</button>
          </p>

          <p className="observe-actions">
            <button className="plain-action" onClick={() => setPicker(picker === 'feel' ? '' : 'feel')}>That's not how I feel</button>
            {now && <button className="plain-action" onClick={() => setPicker(picker === 'vibe' ? '' : 'vibe')}>Wrong vibe for this song</button>}
            <button className="plain-action" onClick={() => void act(async () => setDevices(await api.musicDevices()))}>Choose where it plays</button>
          </p>
          {picker === 'feel' && (
            <p className="chips">{STATES.map(([value, label]) => <button key={value} onClick={() => { setPicker(''); void act(() => api.musicFeel(value)) }}>{label}</button>)}</p>
          )}
          {picker === 'vibe' && (
            <p className="chips">{GROUPS.map(([value, label]) => <button key={value} onClick={() => { setPicker(''); void act(() => api.musicVibe(value)) }}>{label}</button>)}</p>
          )}
          {devices.length > 0 && (
            <p className="chips">{devices.map((device) => <button key={device.id} aria-pressed={device.active} onClick={() => void act(() => api.musicDevice(device.id))}>{device.name}</button>)}</p>
          )}

          {Object.keys(status.groups).length > 0 && (
            <>
              <h3>Your library</h3>
              <p className="row-meta">{GROUPS.map(([value, label]) => status.groups[value] ? <span key={value}>{label} {status.groups[value]}</span> : null)}{status.groups.unsorted ? <span>Unsorted {status.groups.unsorted}</span> : null}</p>
            </>
          )}
        </>
      )}
      {problem && <p className="problem" role="alert">{problem}</p>}
    </div>
  )
}
