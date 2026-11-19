import { useEffect, useRef, useState } from 'react'

import { api } from '../api'
import { clockTime, moodLine, progressNow } from '../musicFormat'
import type { MusicStatus, PlayerEntry, PlayerSearch, PlayerStatus } from '../types'
import { usePerception } from '../useJarvis'

const STATES: [string, string][] = [
  ['focused', 'Focused'], ['deep_thought', 'Deep in thought'], ['love', 'Love or shy'], ['tired', 'Tired'], ['sleepy', 'Sleepy'],
  ['stressed', 'Stressed'], ['bored', 'Bored'], ['happy', 'Happy'], ['excited', 'Excited'], ['sad', 'Sad'],
]
const GROUPS: [string, string][] = [
  ['focus', 'Focus'], ['profound', 'Profound'], ['romantic', 'Romantic'], ['chill', 'Chill'],
  ['upbeat', 'Upbeat'], ['party', 'Party'], ['melancholy', 'Melancholy'], ['intense', 'Intense'],
]
const SECTIONS: [keyof PlayerSearch, string][] = [['tracks', 'Songs'], ['artists', 'Artists'], ['albums', 'Albums'], ['playlists', 'Playlists']]

function Entry({ entry, onPlay, playing }: { entry: PlayerEntry; onPlay: (uri: string) => void; playing: boolean }) {
  return (
    <li>
      <button className="music-entry" aria-current={playing ? 'true' : undefined} onClick={() => onPlay(entry.uri)}>
        {entry.art ? <img src={entry.art} alt="" /> : <span className="music-entry-blank" aria-hidden="true" />}
        <span className="music-entry-words"><span className="music-entry-title">{entry.title}</span><span className="music-entry-detail">{entry.detail}</span></span>
      </button>
    </li>
  )
}

export function Music() {
  const [player, setPlayer] = useState<PlayerStatus | null>(null)
  const [mood, setMood] = useState<MusicStatus | null>(null)
  const [polledAt, setPolledAt] = useState(0)
  const [clock, setClock] = useState(Date.now())
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<PlayerSearch | null>(null)
  const [searching, setSearching] = useState(false)
  const [lists, setLists] = useState<PlayerEntry[] | null>(null)
  const [devices, setDevices] = useState<{ id: string; name: string; active: boolean }[]>([])
  const [picker, setPicker] = useState<'' | 'feel' | 'vibe'>('')
  const [volume, setVolume] = useState<number | null>(null)
  const [problem, setProblem] = useState('')
  const watching = usePerception()
  const volumeTimer = useRef(0)

  const take = (next: PlayerStatus) => { setPlayer(next); setPolledAt(Date.now()) }
  const load = () => {
    void api.player().then(take).catch(() => undefined)
    void api.music().then(setMood).catch(() => undefined)
  }
  useEffect(() => {
    load()
    const poll = window.setInterval(load, 2500)
    const tick = window.setInterval(() => setClock(Date.now()), 500)
    return () => { window.clearInterval(poll); window.clearInterval(tick) }
  }, [])

  const loggedIn = Boolean(player?.logged_in)
  useEffect(() => {
    if (loggedIn && lists === null) void api.playerPlaylists().then(setLists).catch(() => setLists([]))
  }, [loggedIn])

  // Search as you type, after a short pause.
  useEffect(() => {
    const words = query.trim()
    if (words.length < 2) { setFound(null); return }
    const timer = window.setTimeout(() => {
      setSearching(true)
      api.playerSearch(words).then(setFound).catch((cause) => setProblem(cause instanceof Error ? cause.message : 'The search failed.'))
        .finally(() => setSearching(false))
    }, 450)
    return () => window.clearTimeout(timer)
  }, [query])

  async function act(work: () => Promise<unknown>) {
    setProblem('')
    try {
      const result = await work()
      if (result && typeof result === 'object' && 'mood' in (result as object)) take(result as PlayerStatus)
      else if (result && typeof result === 'object' && 'enabled' in (result as object)) setMood(result as MusicStatus)
      load()
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : 'That did not work.')
    }
  }

  function changeVolume(level: number) {
    setVolume(level)
    window.clearTimeout(volumeTimer.current)
    volumeTimer.current = window.setTimeout(() => { void act(() => api.playerControl('volume', level)).then(() => setVolume(null)) }, 350)
  }

  if (!player) return <div className="view"><h2>Music</h2><p className="empty">Checking.</p></div>
  const now = player.now
  const moodOn = player.mood.enabled
  const dim = Boolean(watching?.quality?.dim)
  const at = now ? progressNow(now.progress_ms, now.duration_ms, now.playing, clock - polledAt) : 0
  const play = (uri: string) => void act(() => api.playerPlay(uri))

  return (
    <div className="view music">
      <header className="health-head">
        <h2>Music</h2>
        <button className={'mood-switch' + (moodOn ? ' on' : '')} aria-pressed={moodOn} onClick={() => void act(() => api.musicSettings({ enabled: !moodOn }))}>
          <span className="mood-switch-dot" aria-hidden="true" />{moodOn ? 'Mood music on' : 'Mood music off'}
        </button>
      </header>
      <p className="view-note">Your Spotify, played from here. Switch mood music on and JARVIS chooses songs for how you look.</p>

      {!loggedIn ? (
        <section className="music-login">
          <p className="observe-actions"><button className="plain-action" onClick={() => void act(() => api.musicLogin())}>Log in to Spotify</button></p>
          {player.login.state !== 'idle' && <p className="view-note">{player.login.detail}</p>}
        </section>
      ) : (
        <>
          <section className="music-now" aria-label="Now playing">
            {now?.art ? <img className="music-art" src={now.art} alt={now.album ? 'Cover of ' + now.album : ''} /> : <span className="music-art blank" aria-hidden="true" />}
            <div className="music-now-words">
              {now && now.title ? (
                <>
                  <p className="now-title">{now.title}</p>
                  <p className="now-artist">{now.artist}{now.album ? ' · ' + now.album : ''}</p>
                </>
              ) : <p className="empty">{player.problem || 'Nothing playing. Search for something below, or pick a playlist.'}</p>}
              {now && now.duration_ms > 0 && (
                <div className="music-progress" aria-label={'At ' + clockTime(at) + ' of ' + clockTime(now.duration_ms)}>
                  <span className="music-progress-bar"><span style={{ width: (100 * at / now.duration_ms).toFixed(2) + '%' }} /></span>
                  <span className="music-progress-time">{clockTime(at)} / {clockTime(now.duration_ms)}</span>
                </div>
              )}
              <p className="music-controls" role="group" aria-label="Playback">
                <button onClick={() => void act(() => api.playerControl('previous'))}>Previous</button>
                <button className="music-play" onClick={() => void act(() => api.playerControl('toggle'))}>{now?.playing ? 'Pause' : 'Play'}</button>
                <button onClick={() => void act(() => api.playerControl('next'))}>Next</button>
                {now && <button aria-pressed={now.shuffle} onClick={() => void act(() => api.playerControl(now.shuffle ? 'shuffle_off' : 'shuffle_on'))}>{now.shuffle ? 'Shuffle on' : 'Shuffle off'}</button>}
              </p>
              {now && now.volume !== null && (
                <label className="music-volume">Volume
                  <input type="range" min={0} max={100} step={5} value={volume ?? now.volume} onChange={(event) => changeVolume(Number(event.target.value))} />
                  <span>{volume ?? now.volume}</span>
                </label>
              )}
              {now?.device && <p className="row-meta"><span>on {now.device}</span>
                <button onClick={() => void act(async () => setDevices(devices.length ? [] : await api.musicDevices()))}>{devices.length ? 'Done' : 'Play somewhere else'}</button></p>}
              {!now?.device && <p className="row-meta"><button onClick={() => void act(async () => setDevices(await api.musicDevices()))}>Choose where it plays</button></p>}
            </div>
          </section>
          {devices.length > 0 && (
            <p className="chips">{devices.map((device) => <button key={device.id} aria-pressed={device.active} onClick={() => void act(async () => { await api.musicDevice(device.id); setDevices([]) })}>{device.name}</button>)}</p>
          )}

          <section className={'music-mood' + (moodOn ? ' on' : '')} aria-label="Mood music">
            <p className="music-mood-line">{moodLine(player.mood, dim)}</p>
            {moodOn && player.mood.running && (
              <>
                {watching && !watching.settings.enabled && <p className="problem">Watching is off, so it cannot read your face. Turn it on in the Watching view.</p>}
                {watching?.quality && !watching.quality.ok && watching.settings.enabled && <p className="view-note">{watching.quality.issue}.</p>}
                <p className="observe-actions">
                  {!player.mood.choosing && <button className="plain-action" onClick={() => void act(() => api.musicControl('auto_on'))}>Let mood music choose again</button>}
                  <span className="view-note">Songs to</span>
                  <button className="plain-action" aria-pressed={player.mood.mode === 'match'} onClick={() => void act(() => api.musicSettings({ mode: 'match' }))}>match my mood</button>
                  <button className="plain-action" aria-pressed={player.mood.mode === 'lift'} onClick={() => void act(() => api.musicSettings({ mode: 'lift' }))}>lift my mood</button>
                </p>
                <p className="observe-actions">
                  <button className="plain-action" onClick={() => setPicker(picker === 'feel' ? '' : 'feel')}>That's not how I feel</button>
                  {player.mood.pick && player.mood.choosing && <button className="plain-action" onClick={() => setPicker(picker === 'vibe' ? '' : 'vibe')}>Wrong vibe for this song</button>}
                </p>
                {picker === 'feel' && <p className="chips">{STATES.map(([value, label]) => <button key={value} onClick={() => { setPicker(''); void act(() => api.musicFeel(value)) }}>{label}</button>)}</p>}
                {picker === 'vibe' && <p className="chips">{GROUPS.map(([value, label]) => <button key={value} onClick={() => { setPicker(''); void act(() => api.musicVibe(value)) }}>{label}</button>)}</p>}
                {mood && Object.keys(mood.groups).length > 0 && (
                  <p className="row-meta">{GROUPS.map(([value, label]) => mood.groups[value] ? <span key={value}>{label} {mood.groups[value]}</span> : null)}</p>
                )}
              </>
            )}
          </section>

          <section className="music-find" aria-label="Find music">
            <form className="add-line" role="search" onSubmit={(event) => event.preventDefault()}>
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search Spotify: a song, an artist, an album, a playlist" maxLength={100} />
            </form>
            {searching && <p className="view-note">Searching.</p>}
            {found && SECTIONS.map(([key, label]) => found[key].length > 0 && (
              <div key={key} className="music-results">
                <h3>{label}</h3>
                <ul className="music-list">{found[key].map((entry) => <Entry key={entry.uri} entry={entry} onPlay={play} playing={entry.uri === now?.uri || entry.uri === now?.context} />)}</ul>
              </div>
            ))}
            {found && SECTIONS.every(([key]) => found[key].length === 0) && !searching && <p className="empty">Nothing found.</p>}
          </section>

          {!found && lists && lists.length > 0 && (
            <section aria-label="Your playlists">
              <h3>Your playlists</h3>
              <ul className="music-list grid">{lists.map((entry) => <Entry key={entry.uri} entry={entry} onPlay={play} playing={entry.uri === now?.context} />)}</ul>
            </section>
          )}
        </>
      )}
      {problem && <p className="problem" role="alert">{problem}</p>}
    </div>
  )
}
