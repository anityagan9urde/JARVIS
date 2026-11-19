import { api } from './api'
import { stopAlarm } from './alarm'
import { healthState } from './session'
import { useHealth } from './useJarvis'

/** Over everything while the alarm sounds or JARVIS is asking whether you are all right. */
export function AlarmBanner() {
  const health = useHealth()
  // Nothing shows while JARVIS takes its second look: only a confirmed question or an alarm reaches you.
  if (!health || (!health.alarm && health.fall?.stage !== 'asking')) return null
  const asking = health.fall?.stage === 'asking' && !health.alarm
  const refresh = (view: Promise<import('./types').HealthView>) => { void view.then(healthState.set).catch(() => undefined) }

  if (asking) {
    return (
      <div className="alarm-banner asking" role="alertdialog" aria-live="assertive" aria-label="Are you all right?">
        <p className="alarm-title">Are you all right?</p>
        <p className="alarm-detail">{health.fall?.seen ? 'I saw someone on the floor.' : 'I think you may have fallen.'} If I hear nothing, the alarm sounds.</p>
        {health.fall?.trail && health.fall.trail.length > 0 && (
          <ul className="alarm-trail" aria-label="What I checked">{health.fall.trail.map((step) => <li key={step}>{step}</li>)}</ul>
        )}
        <p className="alarm-actions"><button onClick={() => refresh(api.fallOk())}>I'm all right</button></p>
      </div>
    )
  }
  return (
    <div className="alarm-banner" role="alertdialog" aria-live="assertive" aria-label="Alarm">
      <p className="alarm-title">{health.alarm?.reason === 'fall' ? 'Possible fall' : 'Wake up'}</p>
      <p className="alarm-detail">{health.alarm?.text}</p>
      <p className="alarm-actions">
        <button onClick={() => { stopAlarm(); refresh(api.stopAlarm()) }}>{health.alarm?.reason === 'fall' ? "I'm all right, stop" : 'Stop the alarm'}</button>
        <span className="alarm-hint">Ctrl+Alt+S stops it from anywhere</span>
      </p>
    </div>
  )
}
