import { useState } from 'react'

import { api } from '../api'
import { healthState } from '../session'
import type { HealthCheck, HealthDay, HealthView } from '../types'
import { useHealth, usePerception } from '../useJarvis'

function todayWords(check: HealthCheck): string[] {
  const t = check.today
  const words: string[] = []
  if (typeof t.sitting_minutes === 'number' && t.sitting_minutes > 0) words.push('sitting ' + t.sitting_minutes + ' min without a break')
  if (typeof t.screen_minutes === 'number' && t.screen_minutes > 0) words.push('on the screen ' + t.screen_minutes + ' min')
  if (typeof t.blink_rate === 'number' && t.blink_rate > 0) words.push(t.blink_rate + ' blinks a minute')
  if (typeof t.eyelid_closure === 'number' && t.eyelid_closure > 0) words.push('eyelids closed ' + t.eyelid_closure + '% of the last minute')
  if (typeof t.tense_minutes === 'number' && t.tense_minutes > 0) words.push('tense for ' + t.tense_minutes + ' min')
  if (typeof t.aqi === 'number') words.push('AQI ' + t.aqi)
  if (t.first_seen) words.push('first seen ' + t.first_seen)
  if (t.last_seen) words.push('last seen ' + t.last_seen)
  if (t.learned === false) words.push('upright posture not learned yet')
  if (typeof t.upright === 'number') words.push(t.upright + '% of your upright height')
  return words
}

function hours(minutes: number): string {
  if (!minutes) return 'none'
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h ? h + ' h' + (m ? ' ' + m + ' min' : '') : m + ' min'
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
        <line x1={0} x2={width} y1={60.5} y2={60.5} />
      </svg>
      <figcaption>Time at the desk, last 14 days</figcaption>
    </figure>
  )
}

export function Health() {
  const health = useHealth()
  const seen = usePerception()
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [wipeArmed, setWipeArmed] = useState(false)
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')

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

  if (!health) return <div className="view"><h2>Health</h2><p className="empty">Checking.</p></div>
  const watching = health.watching.running && !health.watching.paused
  const today = health.trends[health.trends.length - 1]
  const vitals = health.checks.find((check) => check.name === 'vitals')

  return (
    <div className="view health">
      <h2>Health</h2>
      <p className="view-note">Numbers about your body, read from the webcam and kept on this computer. Gentle reminders, a wake-up alarm, and a watch for falls. This is not medical advice or a medical device.</p>
      {!watching && <p className="problem">Watching is off, so the checks are paused. Turn it on in the Watching view.</p>}
      {watching && seen?.face && seen.quality && !seen.quality.ok && (
        <p className="view-note">{seen.quality.issue}. I can tell you're here, but I can't read your eyes, so the eye checks and the wake-up alarm wait for better light.</p>
      )}

      {today && (
        <p className="health-today">
          {today.sitting_minutes ? 'At the desk ' + hours(today.sitting_minutes) + ' today' + (today.first_seen ? ', since ' + today.first_seen : '') + '.' : 'No time at the desk yet today.'} {today.nudges ? today.nudges + (today.nudges === 1 ? ' reminder.' : ' reminders.') : 'No reminders yet.'}
        </p>
      )}

      <h3>Keep me awake</h3>
      <p className="view-note">When this is on and your eyes stay closed for 30 seconds at the desk, a loud synth alarm plays until your eyes open. Ctrl+Alt+S stops it.</p>
      <p className="observe-actions">
        <button className="plain-action" aria-pressed={health.keep_awake} disabled={Boolean(busy)} onClick={() => void run('awake', () => api.wellbeingSettings({ keep_awake: !health.keep_awake }))}>
          {health.keep_awake ? 'Turn keep me awake off' : 'Turn keep me awake on'}
        </button>
        <span className="view-note">{health.armed ? 'Armed now.' : 'Not armed.'}</span>
      </p>
      <p className="observe-actions">
        <span className="view-note">{health.schedule ? 'Also every day from ' + health.schedule.start + ' to ' + health.schedule.end + '.' : 'Or arm it every day between'}</span>
        {!health.schedule ? (
          <>
            <label className="inline-select">from <input type="time" value={start} onChange={(event) => setStart(event.target.value)} /></label>
            <label className="inline-select">to <input type="time" value={end} onChange={(event) => setEnd(event.target.value)} /></label>
            <button className="plain-action" disabled={!start || !end || Boolean(busy)} onClick={() => void run('schedule', () => api.wellbeingSettings({ schedule: { start, end } }))}>Save the times</button>
          </>
        ) : <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('schedule', () => api.wellbeingSettings({ schedule: null }))}>Remove the times</button>}
      </p>

      <h3>Checks</h3>
      <ul className="health-checks">
        {health.checks.filter((check) => check.name !== 'asleep').map((check) => {
          const words = todayWords(check)
          return (
            <li key={check.name}>
              <div className="health-check-head">
                <span className="row-title">{check.title}</span>
                <button className="plain-action" aria-pressed={check.on} disabled={Boolean(busy)}
                  onClick={() => void run(check.name, () => api.wellbeingSettings({ checks: { [check.name]: !check.on } }))}>
                  {check.on ? 'On' : 'Off'}
                </button>
              </div>
              <p className="view-note">{check.about}</p>
              {check.on && words.length > 0 && <p className="row-meta">{words.map((word) => <span key={word}>{word}</span>)}</p>}
              {check.name === 'posture' && check.on && (
                <p><button className="plain-action" disabled={Boolean(busy) || !watching} onClick={() => void run('posture', () => api.learnPosture())}>
                  {busy === 'posture' ? 'Hold still' : check.today.learned ? 'Learn my upright posture again' : 'Sit up straight, then learn my upright posture'}
                </button></p>
              )}
              {check.name === 'vitals' && check.on && (
                <>
                  <p><button className="plain-action" disabled={Boolean(busy) || !watching || health.watching.measuring} onClick={() => void run('pulse', () => api.measurePulse())}>
                    {health.watching.measuring ? 'Measuring. Keep still for 30 seconds' : 'Measure my pulse now'}
                  </button></p>
                  {health.pulse && <p className="row-meta"><span>Last reading {Math.round(health.pulse.bpm)} beats a minute</span><span>quality {Math.round(health.pulse.quality * 100)}%</span></p>}
                  {health.pulse_note && <p className="view-note">{health.pulse_note}</p>}
                </>
              )}
            </li>
          )
        })}
      </ul>

      {health.trends.length > 0 && (
        <>
          <h3>Last two weeks</h3>
          <Trend days={health.trends} />
          <ul className="health-days">
            {health.trends.slice().reverse().filter((day) => day.sitting_minutes || day.nudges).slice(0, 7).map((day) => (
              <li key={day.day} className="row-meta">
                <span className="row-title">{new Date(day.day + 'T12:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })}</span>
                <span>{hours(day.sitting_minutes)} at the desk</span>
                {day.first_seen && <span>{day.first_seen} to {day.last_seen}</span>}
                <span>{day.nudges} {day.nudges === 1 ? 'reminder' : 'reminders'}</span>
                {day.alarms > 0 && <span>{day.alarms} {day.alarms === 1 ? 'alarm' : 'alarms'}</span>}
                {day.pulse !== null && vitals?.on && <span>pulse {day.pulse}</span>}
              </li>
            ))}
          </ul>
        </>
      )}

      {health.events.length > 0 && (
        <>
          <h3>Today's reminders and alerts</h3>
          <ul className="health-events">
            {health.events.slice().reverse().slice(0, 12).map((item) => (
              <li key={item.at + item.text} className="row-meta">
                <span>{new Date(item.at * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</span>
                <span>{item.text}</span>
              </li>
            ))}
          </ul>
        </>
      )}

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
      {note && <p className="problem" role="alert">{note}</p>}
    </div>
  )
}
