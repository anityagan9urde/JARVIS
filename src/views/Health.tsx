import { useEffect, useState } from 'react'

import { api } from '../api'
import { beatSeconds, measuringLeft, sinceWords, sparkPath } from '../healthFormat'
import { healthState, perceptionState } from '../session'
import type { HealthCheck, HealthDay, HealthLiveReply, HealthView } from '../types'
import { useHealth } from '../useJarvis'
import { useTween } from '../useTween'

const BODY_WORDS: Record<string, string> = { sitting: 'Sitting', standing: 'Standing', away: 'Away' }

function todayWords(check: HealthCheck): string[] {
  const t = check.today
  const words: string[] = []
  if (typeof t.sitting_minutes === 'number' && t.sitting_minutes > 0) words.push('sitting ' + t.sitting_minutes + ' min without a break')
  if (typeof t.screen_minutes === 'number' && t.screen_minutes > 0) words.push('on the screen ' + t.screen_minutes + ' min')
  if (typeof t.eyelid_closure === 'number' && t.eyelid_closure > 0) words.push('eyelids closed ' + t.eyelid_closure + '% of the last minute')
  if (typeof t.tense_minutes === 'number' && t.tense_minutes > 0) words.push('tense for ' + t.tense_minutes + ' min')
  if (typeof t.aqi === 'number') words.push('AQI ' + t.aqi)
  if (t.first_seen) words.push('first seen ' + t.first_seen)
  if (t.learned === false) words.push('upright posture not learned yet')
  return words
}

function hours(minutes: number): string {
  if (!minutes) return 'none'
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h ? h + ' h' + (m ? ' ' + m + ' min' : '') : m + ' min'
}

/** The live polling: keeps the camera's heart rate running while this page is open. */
function useLive(): HealthLiveReply | null {
  const [live, setLive] = useState<HealthLiveReply | null>(null)
  useEffect(() => {
    let alive = true
    let timer = 0
    const poll = async () => {
      try {
        const reply = await api.wellbeingLive()
        if (alive) setLive(reply)
      } catch {
        // the worker may be restarting
      }
      if (alive) timer = window.setTimeout(poll, 1000)
    }
    void poll()
    return () => { alive = false; window.clearTimeout(timer) }
  }, [])
  return live
}

function Heart({ live, watching, measuring, onStartWatching }: { live: HealthLiveReply['live'] | null; watching: boolean; measuring: boolean; onStartWatching: () => void }) {
  const bpm = live?.heart.bpm ?? null
  const shown = useTween(bpm, 900)
  const history = (live?.heart.history ?? []) as [number, number][]
  const path = sparkPath(history, 320, 44)
  let caption = 'beats a minute, read from tiny colour changes in your face'
  if (!watching) caption = 'Watching is off, so I cannot see your face.'
  else if (measuring) caption = 'Measuring closely. Keep still.'
  else if (live?.body.state === 'away' && bpm === null) caption = 'Come back to the desk and I will pick it up.'
  else if (bpm === null) caption = 'Settling. Sit still, facing the camera, for about twenty seconds.'
  else if ((live?.heart.quality ?? 0) < 0.45) caption = 'beats a minute, a rough reading. Stillness and light make it steadier.'
  return (
    <section className="heart" aria-label="Heart rate">
      <div className="heart-figure">
        <span className={'heart-dot' + (bpm ? ' beating' : '')} style={{ animationDuration: beatSeconds(bpm) + 's' }} aria-hidden="true" />
        <span className={'heart-number' + (shown === null ? ' no-reading' : '')} aria-live="polite">{shown === null ? '–' : Math.round(shown)}</span>
        <span className="heart-unit">bpm</span>
      </div>
      <p className="heart-caption">{caption}</p>
      {!watching && <p><button className="plain-action" onClick={onStartWatching}>Start watching</button></p>}
      {path && (
        <svg className="heart-spark" viewBox="0 0 320 44" preserveAspectRatio="none" role="img" aria-label="Heart rate over the last three minutes">
          <defs>
            <linearGradient id="spark-fade" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0" stopColor="var(--ember)" stopOpacity="0" />
              <stop offset="0.35" stopColor="var(--ember)" stopOpacity="0.55" />
              <stop offset="1" stopColor="var(--filament)" stopOpacity="1" />
            </linearGradient>
          </defs>
          <path d={path} fill="none" stroke="url(#spark-fade)" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>
      )}
    </section>
  )
}

function Reading({ label, value, note, tone }: { label: string; value: string | null; note?: string; tone?: string }) {
  return (
    <div className={'reading' + (tone ? ' tone-' + tone : '') + (value === null ? ' empty-reading' : '')}>
      <span key={value ?? 'none'} className="reading-value">{value ?? '–'}</span>
      <span className="reading-label">{label}{note ? <span className="reading-note">{note}</span> : null}</span>
    </div>
  )
}

function RightNow({ live }: { live: HealthLiveReply['live'] | null }) {
  const blink = useTween(live?.eyes?.blink_rate ?? null)
  const attention = useTween(live?.attention ?? null)
  const upright = useTween(live?.posture?.upright ?? null)
  const away = !live || live.body.state === 'away'
  return (
    <section className="right-now" aria-label="Right now">
      <Reading label="mood" value={away ? null : live?.mood?.label ?? null} note={live?.mood ? 'for ' + sinceWords(live.mood.since_s) : undefined} />
      <Reading label="body" value={live ? BODY_WORDS[live.body.state] ?? live.body.state : null} note={live ? 'for ' + sinceWords(live.body.since_s) : undefined} />
      <Reading label="posture" value={upright === null ? null : live?.posture?.word ?? null} note={upright === null ? 'learn it below' : Math.round(upright) + '% of upright'}
        tone={live?.posture?.word === 'slouching' ? 'warn' : undefined} />
      <Reading label="blinks a minute" value={blink === null ? null : String(Math.round(blink))} tone={blink !== null && blink < 8 ? 'warn' : undefined} />
      <Reading label="eyes on screen" value={attention === null ? null : Math.round(attention) + '%'} />
      <Reading label="tension" value={live?.tension ?? null} tone={live?.tension === 'high' ? 'warn' : undefined} />
    </section>
  )
}

function Trend({ days }: { days: HealthDay[] }) {
  const most = Math.max(60, ...days.map((day) => day.sitting_minutes))
  const width = 14 * days.length
  return (
    <figure className="health-trend">
      <svg viewBox={`0 0 ${width} 64`} role="img" aria-label="Minutes at the desk each day, last two weeks">
        {days.map((day, index) => {
          const height = Math.max(day.sitting_minutes ? 2 : 0, (day.sitting_minutes / most) * 56)
          return <rect key={day.day} x={index * 14 + 3} y={60 - height} width={8} height={height} rx={2}><title>{day.day}: {hours(day.sitting_minutes)}</title></rect>
        })}
      </svg>
      <figcaption>Time at the desk, last 14 days</figcaption>
    </figure>
  )
}

export function Health() {
  const health = useHealth()
  const reply = useLive()
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [rehearsal, setRehearsal] = useState<string[]>([])
  const [wipeArmed, setWipeArmed] = useState(false)
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [measureStarted, setMeasureStarted] = useState<number | null>(null)
  const [clock, setClock] = useState(Date.now())

  const measuring = Boolean(reply?.watching.measuring ?? health?.watching.measuring)
  useEffect(() => {
    if (!measuring) { setMeasureStarted(null); return }
    setMeasureStarted((started) => started ?? Date.now())
    const timer = window.setInterval(() => setClock(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [measuring])

  async function run(label: string, work: () => Promise<HealthView | unknown>) {
    setBusy(label)
    setNote('')
    try {
      const result = await work()
      if (result && typeof result === 'object' && 'checks' in (result as object)) healthState.set(result as HealthView)
      else healthState.set(await api.wellbeing())
    } catch (cause) {
      setNote(cause instanceof Error ? cause.message : 'That did not work.')
    } finally {
      setBusy('')
    }
  }

  async function exportData() {
    const data = await api.exportHealth()
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'jarvis-health-' + new Date().toISOString().slice(0, 10) + '.json'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 5000)
  }

  const watchingInfo = reply?.watching ?? health?.watching
  const watching = Boolean(watchingInfo?.running && !watchingInfo.paused)
  const live = reply?.live ?? health?.live ?? null
  const today = health?.trends[health.trends.length - 1]
  const left = measureStarted !== null ? measuringLeft(measureStarted, clock, 30) : 0

  return (
    <div className="view health">
      <header className="health-head">
        <h2>Health</h2>
        <button className="measure" disabled={!watching || measuring || Boolean(busy)} onClick={() => void run('pulse', () => api.measurePulse())}>
          <span className="measure-dot" aria-hidden="true" />
          {measuring ? 'Measuring, ' + left + ' s. Keep still' : 'Measure my pulse'}
        </button>
      </header>
      <p className="view-note">Read from the webcam, kept on this computer. Not medical advice.</p>
      {health?.cameras?.desk_covered && <p className="view-note">The desk camera is covered. Readings and fall checks at the desk wait until it can see again.</p>}
      {health?.cameras?.room_covered && <p className="view-note">The room camera is covered, so it cannot watch for falls.</p>}

      <Heart live={live} watching={watching} measuring={measuring}
        onStartWatching={() => void api.perceptionSettings({ enabled: true }).then(perceptionState.set).catch((cause) => setNote(String(cause)))} />
      {health?.pulse && (
        <p className="heart-last">Last close reading {Math.round(health.pulse.bpm)} bpm, {new Date(health.pulse.at * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}{health.pulse_note ? '' : '.'}</p>
      )}
      {health?.pulse_note && !measuring && <p className="view-note">{health.pulse_note}</p>}

      <RightNow live={live} />

      {health && (
        <>
          <section className="health-section">
            <h3>Today</h3>
            {today && (
              <p className="health-today">
                {today.sitting_minutes ? 'At the desk ' + hours(today.sitting_minutes) + (today.first_seen ? ' since ' + today.first_seen : '') + '.' : 'No time at the desk yet today.'}
                {' '}{today.nudges ? today.nudges + (today.nudges === 1 ? ' reminder.' : ' reminders.') : 'No reminders yet.'}
                {reply?.averages.heart_rate ? ' Heart rate around ' + reply.averages.heart_rate + ' over the last ten minutes.' : ''}
              </p>
            )}
            {health.trends.length > 0 && <Trend days={health.trends} />}
          </section>

          <section className="health-section">
            <h3>Keep me awake</h3>
            <p className="observe-actions">
              <button className="plain-action" aria-pressed={health.keep_awake} disabled={Boolean(busy)} onClick={() => void run('awake', () => api.wellbeingSettings({ keep_awake: !health.keep_awake }))}>
                {health.keep_awake ? 'Turn it off' : 'Turn it on'}
              </button>
              <span className="view-note">{health.armed ? 'Armed. If your eyes stay closed for 30 seconds, the alarm plays.' : 'A loud alarm if your eyes stay closed for 30 seconds. Ctrl+Alt+S stops it.'}</span>
            </p>
            <p className="observe-actions">
              {health.schedule ? (
                <>
                  <span className="view-note">Also every day from {health.schedule.start} to {health.schedule.end}.</span>
                  <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('schedule', () => api.wellbeingSettings({ schedule: null }))}>Remove the times</button>
                </>
              ) : (
                <>
                  <span className="view-note">Or every day</span>
                  <label className="inline-select">from <input type="time" value={start} onChange={(event) => setStart(event.target.value)} /></label>
                  <label className="inline-select">to <input type="time" value={end} onChange={(event) => setEnd(event.target.value)} /></label>
                  <button className="plain-action" disabled={!start || !end || Boolean(busy)} onClick={() => void run('schedule', () => api.wellbeingSettings({ schedule: { start, end } }))}>Save the times</button>
                </>
              )}
            </p>
          </section>

          <section className="health-section">
            <h3>Checks</h3>
            <ul className="health-checks">
              {health.checks.filter((check) => check.name !== 'asleep').map((check) => {
                const words = todayWords(check)
                return (
                  <li key={check.name} className={check.on ? 'on' : 'off'}>
                    <div className="health-check-head">
                      <span className="check-title">{check.title}</span>
                      <button className="check-switch" role="switch" aria-checked={check.on} aria-label={check.title} disabled={Boolean(busy)}
                        onClick={() => void run(check.name, () => api.wellbeingSettings({ checks: { [check.name]: !check.on } }))}>
                        <span aria-hidden="true" />
                      </button>
                    </div>
                    <p className="check-about">{check.about}</p>
                    {check.on && words.length > 0 && <p className="row-meta">{words.map((word) => <span key={word}>{word}</span>)}</p>}
                    {check.name === 'fall' && check.on && (
                      <>
                        <p><button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('rehearse', async () => {
                          const found = await api.fallRehearse()
                          setRehearsal(found.trail.concat(found.verdict === 'fine' ? 'Result: no fall.' : found.verdict === 'fallen' ? 'Result: it would ask, having seen someone on the floor.' : 'Result: it would ask you.'))
                        })}>{busy === 'rehearse' ? 'Checking, about half a minute' : 'Test the fall check now (no alarm)'}</button></p>
                        {rehearsal.length > 0 && <ul className="alarm-trail">{rehearsal.map((step) => <li key={step}>{step}</li>)}</ul>}
                      </>
                    )}
                    {check.name === 'posture' && check.on && (
                      <p><button className="plain-action" disabled={Boolean(busy) || !watching} onClick={() => void run('posture', () => api.learnPosture())}>
                        {busy === 'posture' ? 'Hold still' : check.today.learned ? 'Learn my upright posture again' : 'Sit up straight, then learn my upright posture'}
                      </button></p>
                    )}
                  </li>
                )
              })}
            </ul>
          </section>

          {health.events.length > 0 && (
            <section className="health-section">
              <h3>Reminders and alerts today</h3>
              <ul className="health-events">
                {health.events.slice().reverse().slice(0, 10).map((item) => (
                  <li key={item.at + item.text} className="row-meta">
                    <span>{new Date(item.at * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</span>
                    <span>{item.text}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="health-section">
            <h3>Your data</h3>
            <p className="observe-actions">
              <button className="plain-action" onClick={() => void exportData().catch((cause) => setNote(cause instanceof Error ? cause.message : 'Export failed.'))}>Save my health data as a file</button>
              {wipeArmed ? (
                <>
                  <button className="plain-action danger" onClick={() => { setWipeArmed(false); void run('wipe', () => api.wipeHealth()) }}>Yes, delete all health data</button>
                  <button className="plain-action" onClick={() => setWipeArmed(false)}>Keep it</button>
                </>
              ) : <button className="plain-action danger" onClick={() => setWipeArmed(true)}>Delete all health data</button>}
            </p>
          </section>
        </>
      )}
      {note && <p className="problem" role="alert">{note}</p>}
    </div>
  )
}
