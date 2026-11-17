// The wake-up alarm: a retro synth played live with Web Audio, through the speaker JARVIS speaks on.
// Two detuned saw waves per note, a resonant low-pass filter sweeping open, and volume that rises.

import { cutoffAt, noteHz, STEP_S, stepsBetween, volumeAt } from './alarmPattern'
import { audioContext } from './voice'

const LOOKAHEAD_S = 1.5 // timers in a hidden window can fire late, so schedule well ahead
const TICK_MS = 200

let running: { stop: () => void } | null = null

export function alarmPlaying(): boolean {
  return running !== null
}

export async function startAlarm(): Promise<void> {
  if (running) return
  const context = await audioContext()
  if (context.state === 'suspended') await context.resume()
  const master = context.createGain()
  master.gain.value = 0.25
  const compressor = context.createDynamicsCompressor()
  master.connect(compressor)
  compressor.connect(context.destination)

  const begin = context.currentTime + 0.05
  let scheduled = 0
  const schedule = () => {
    const now = context.currentTime - begin
    for (const step of stepsBetween(scheduled, now + LOOKAHEAD_S)) {
      const at = begin + step * STEP_S
      const offset = step * STEP_S
      const filter = context.createBiquadFilter()
      filter.type = 'lowpass'
      filter.Q.value = 9
      filter.frequency.setValueAtTime(cutoffAt(offset), at)
      const envelope = context.createGain()
      envelope.gain.setValueAtTime(0.0001, at)
      envelope.gain.exponentialRampToValueAtTime(0.35, at + 0.01)
      envelope.gain.exponentialRampToValueAtTime(0.0001, at + STEP_S * 0.95)
      filter.connect(envelope)
      envelope.connect(master)
      for (const detune of [-9, 9]) {
        const oscillator = context.createOscillator()
        oscillator.type = 'sawtooth'
        oscillator.frequency.setValueAtTime(noteHz(step), at)
        oscillator.detune.value = detune
        oscillator.connect(filter)
        oscillator.start(at)
        oscillator.stop(at + STEP_S)
      }
      master.gain.setValueAtTime(volumeAt(offset), at)
    }
    scheduled = Math.max(scheduled, now + LOOKAHEAD_S)
  }
  schedule()
  const timer = window.setInterval(schedule, TICK_MS)
  running = {
    stop() {
      window.clearInterval(timer)
      const at = context.currentTime
      master.gain.cancelScheduledValues(at)
      master.gain.setValueAtTime(master.gain.value, at)
      master.gain.linearRampToValueAtTime(0, at + 0.08)
      window.setTimeout(() => { master.disconnect(); compressor.disconnect() }, 2000)
    },
  }
}

export function stopAlarm(): void {
  running?.stop()
  running = null
}
