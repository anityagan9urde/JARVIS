import { useEffect, useState } from 'react'
import { Power } from 'lucide-react'

/** Turns JARVIS off completely: camera, music, reminders and the window, until it is started again. */
export function TurnOff() {
  const [asking, setAsking] = useState(false)
  const [going, setGoing] = useState(false)
  useEffect(() => {
    if (!asking) return
    const timer = window.setTimeout(() => setAsking(false), 6000)
    return () => window.clearTimeout(timer)
  }, [asking])
  if (going) return <span className="turn-off-note" role="status">Turning off</span>
  if (asking) {
    return (
      <span className="turn-off-ask" role="group" aria-label="Turn JARVIS off?">
        <span>Turn off?</span>
        <button onClick={() => { setGoing(true); void window.jarvis?.quit?.() }}>Yes</button>
        <button onClick={() => setAsking(false)}>No</button>
      </span>
    )
  }
  return (
    <button className="turn-off" title="Turn JARVIS off until you start it again" aria-label="Turn JARVIS off" onClick={() => setAsking(true)}>
      <Power size={15} strokeWidth={1.8} aria-hidden="true" />
    </button>
  )
}
