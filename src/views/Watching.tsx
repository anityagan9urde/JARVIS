import { useState } from 'react'

import { api } from '../api'
import { perceptionState } from '../session'
import type { PerceptionState } from '../types'
import { usePerception } from '../useJarvis'

const CAMERA_WORDS: Record<string, string> = {
  off: 'Off.', starting: 'Starting the camera.', ok: 'Watching.', paused: 'Paused. The camera is off.',
  unavailable: 'The camera is busy or missing. If the Mood Music app is open, close it.', reconnecting: 'The camera dropped out. Reconnecting.',
  model_failed: 'A vision model failed to load. Retrying.', restarting: 'Restarting after a problem.', error: 'Something keeps failing. Retrying.',
}

const GESTURE_WORDS: Record<string, string> = {
  next: 'next song', previous: 'previous song', volume_up: 'volume up', volume_down: 'volume down',
  taskview_open: 'Task View', pick: 'picked a window', cancel: 'cancelled',
}

function gestureLine(state: PerceptionState): string {
  if (state.gestures_available === false) return 'The hand model is missing, so gestures are off.'
  const ready = state.armed ? 'Ready for a gesture.' : 'Raise an open palm to start.'
  const last = state.last_gesture ? ' Last: ' + (GESTURE_WORDS[state.last_gesture.kind] ?? state.last_gesture.kind) + '.' : ''
  return ready + last
}

function who(state: PerceptionState): string {
  if (!state.face) return 'Nobody is at the desk.'
  if (!state.enrolled) return 'Someone is at the desk. Teach me your face so I know it is you.'
  if (state.owner === null) return 'Someone is at the desk. Checking who.'
  if (state.owner) return state.faces > 1 ? 'You are here, and someone else is too.' : 'You are at the desk.'
  return 'Someone else is at the desk.'
}

export function Watching() {
  const state = usePerception()
  const [frame, setFrame] = useState('')
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')

  async function run(label: string, work: () => Promise<unknown>) {
    setBusy(label)
    setNote('')
    try {
      await work()
      perceptionState.set(await api.perception())
    } catch (cause) {
      setNote(cause instanceof Error ? cause.message : 'That did not work.')
    } finally {
      setBusy('')
    }
  }

  if (!state) return <div className="view"><h2>Watching</h2><p className="empty">Checking the camera.</p></div>
  const on = state.settings.enabled
  const live = state.running && !state.paused
  const camera = state.settings.camera_index

  return (
    <div className="view watching">
      <h2>Watching</h2>
      <p className="view-note">
        I watch through the webcam to read how you are doing, choose music for it, and greet you when you come back.
        Pictures stay in memory and are never saved or sent anywhere. Ctrl+Alt+P pauses me from anywhere.
      </p>

      <p className="watch-state" data-live={live ? 'yes' : 'no'}>{CAMERA_WORDS[state.camera] ?? state.camera}</p>
      <p className="observe-actions">
        <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('switch', () => api.perceptionSettings({ enabled: !on }))}>
          {on ? 'Stop watching' : 'Start watching'}
        </button>
        {state.running && (
          <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('pause', () => api.perceptionToggle())}>
            {state.paused ? 'Resume' : 'Pause'}
          </button>
        )}
        <label className="inline-select">Camera
          <select value={camera ?? ''} disabled={Boolean(busy)} onChange={(event) => void run('camera', () => api.perceptionSettings({ camera_index: Number(event.target.value) }))}>
            {camera === null && <option value="">Same as Mood Music</option>}
            {[0, 1, 2, 3].map((index) => <option key={index} value={index}>Camera {index + 1}</option>)}
          </select>
        </label>
      </p>

      <h3>Hand gestures</h3>
      <p className="view-note">
        Control the PC with one hand while watching is on. Hold an open palm still for a moment first. Then flick left for the next song or right for the previous one (only while something is playing), pinch and slide up or down for the volume, or bunch your fingertips and pull back for Task View: move to choose, open your hand to pick, drop it to cancel.
      </p>
      <p className="observe-actions">
        <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('gestures', () => api.perceptionSettings({ gestures: !state.settings.gestures }))}>
          {state.settings.gestures ? 'Turn hand gestures off' : 'Turn hand gestures on'}
        </button>
      </p>
      {state.settings.gestures && live && <p className="view-note" role="status">{gestureLine(state)}</p>}

      {live && (
        <>
          <p className="watch-who">{who(state)}</p>
          {state.mood && state.face && state.quality?.ok !== false ? (
            <div className="watch-mood">
              <p className="watch-mood-label">{state.mood.label}</p>
              <p className="row-meta">{state.mood.reason ? <span>{state.mood.reason}</span> : null}{state.mood.held_s > 0 ? <span>for {Math.round(state.mood.held_s)} seconds</span> : null}</p>
            </div>
          ) : state.mood ? <p className="view-note">Last reading: {state.mood.label.toLowerCase()}.</p> : null}
          {state.quality && !state.quality.ok && <p className="problem">{state.quality.issue}. Readings pause until the picture is usable.</p>}
          {state.calibration !== null && <p className="view-note">Learning your resting face: {Math.round(state.calibration * 100)}%. Look at the screen and relax.</p>}

          <h3>What the camera sees</h3>
          <p><button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('frame', async () => setFrame((await api.perceptionFrame()).image))}>Show me one picture</button></p>
          {frame && <><img className="capture" src={frame} alt="What the camera sees right now" /><p><button className="plain-action" onClick={() => setFrame('')}>Discard it</button></p></>}

          <h3>Your face</h3>
          <p className="view-note">
            {state.enrolled ? 'I know your face, so I greet only you and ignore visitors. I keep a set of numbers, never a picture.' : 'Until I know your face, anyone at the desk counts as you.'}
          </p>
          <p className="observe-actions">
            <button className="plain-action" disabled={Boolean(busy)} onClick={() => void run('enroll', async () => {
              const result = await api.enroll(8)
              setNote('Learned your face from ' + result.samples + ' looks.')
            })}>{busy === 'enroll' ? 'Look at the screen and turn your head a little' : state.enrolled ? 'Learn my face again' : 'Learn my face'}</button>
            {state.enrolled && <button className="plain-action danger" disabled={Boolean(busy)} onClick={() => void run('forget', () => api.forgetOwner())}>Forget my face</button>}
            <button className="plain-action" disabled={Boolean(busy) || state.calibration !== null} onClick={() => void run('calibrate', () => api.calibrate())}>Learn my resting face (20 seconds)</button>
          </p>
        </>
      )}

      {note && <p className="view-note" role="status">{note}</p>}
      {state.crashes > 0 && <p className="view-note">The camera process restarted {state.crashes} {state.crashes === 1 ? 'time' : 'times'} since JARVIS started.</p>}
      {state.cpu_percent !== null && live && <p className="view-note">Using {state.cpu_percent < 0.1 ? 'under 0.1' : state.cpu_percent.toFixed(1)}% of the processor.</p>}
    </div>
  )
}
