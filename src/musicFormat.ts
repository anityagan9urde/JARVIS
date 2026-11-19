/** Small pure helpers for the Music view. */

/** 3:07, or 1:02:09 for long ones. */
export function clockTime(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return hours ? hours + ':' + String(minutes).padStart(2, '0') + ':' + seconds : minutes + ':' + seconds
}

/** Where the song is now, moving on between polls while it plays, never past its end. */
export function progressNow(progressMs: number, durationMs: number, playing: boolean, sinceMs: number): number {
  const moved = playing ? progressMs + Math.max(0, sinceMs) : progressMs
  return durationMs > 0 ? Math.min(moved, durationMs) : moved
}

/** What mood music is doing, in one line. */
export function moodLine(mood: { enabled: boolean; running: boolean; choosing: boolean; pick: { group: string; reason: string } | null }, dim: boolean): string {
  if (!mood.enabled) return 'Off. You choose what plays.'
  if (!mood.running) return 'Starting.'
  if (!mood.choosing) return 'Waiting while you choose. It picks again when you ask it to.'
  const light = dim ? ' Reading your face in low light.' : ''
  if (!mood.pick) return 'Choosing songs for how you look. The first one starts when it can see your face.' + light
  return 'Chose ' + mood.pick.group + ': ' + mood.pick.reason + '.' + light
}
