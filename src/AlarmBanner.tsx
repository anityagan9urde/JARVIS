import { api } from './api'
import { stopAlarm } from './alarm'
import { healthState } from './session'
import { useHealth } from './useJarvis'

/** Over everything while the alarm sounds or JARVIS is asking whether you are all right. */
export function AlarmBanner() {
  const health = useHealth()
  if (!health || (!health.alarm && !health.fall)) return null
  const asking = health.fall && health.fall.stage !== 'alarm' && !health.alarm
  const refresh = (view: Promise<import('./types').HealthView>) => { void view.then(healthState.set).catch(() => undefined) }

  if (asking) {
    return (
      <div className="alarm-banner asking" role="alertdialog" aria-live="assertive" aria-label="Are you all right?">
        <p className="alarm-title">Are you all right?</p>
        <p className="alarm-detail">{health.fall?.stage === 'confirming' ? 'I think you may have fallen. Taking a second look.' : 'I think you may have fallen. If I hear nothing, the alarm sounds.'}</p>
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
