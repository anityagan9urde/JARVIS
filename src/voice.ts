// JARVIS's voice in the renderer: playback, choice of speaker, and a live loudness reading.
// Audio goes through Web Audio, so the same graph feeds the speaker and the loudness meter.

import { request } from './api'
import { matchOutput, newHeadset, type OutputDevice } from './outputMatch'
import { createSpeechQueue } from './speechQueue'

const STORED_OUTPUT = 'jarvis.outputDevice'

type SinkContext = AudioContext & { setSinkId?: (id: string) => Promise<void>; sinkId?: string }
export type ClientAction = { name: string; arguments: Record<string, unknown> }

let context: SinkContext | null = null
let analyser: AnalyserNode | null = null
let gain: GainNode | null = null
let playing = 0
let volume = 1
let outputs: OutputDevice[] | null = null
let meter = 0
const METER_MS = 40
const listeners = new Set<(level: number) => void>()

function graph(): { context: SinkContext; analyser: AnalyserNode; gain: GainNode } {
  if (!context || !analyser || !gain) {
    context = new AudioContext() as SinkContext
    analyser = context.createAnalyser()
    analyser.fftSize = 512
    gain = context.createGain()
    gain.gain.value = volume
    analyser.connect(gain)
    gain.connect(context.destination)
    watchDevices()
  }
  return { context, analyser, gain }
}

function stored(): string | null {
  try { return localStorage.getItem(STORED_OUTPUT) } catch { return null }
}

function forget() {
  try { localStorage.removeItem(STORED_OUTPUT) } catch { /* storage may be unavailable */ }
}

let watching = false

/**
 * Follow speakers and headsets as they come and go:
 * a headset that is plugged in or connects takes over; when the chosen speaker disappears, sound goes back
 * to the Windows default; and while following the default, a change of default is picked up.
 */
function watchDevices() {
  if (watching || !navigator.mediaDevices?.addEventListener) return
  watching = true
  void listOutputs().then(async (found) => {
    outputs = found
    // A headset already connected at start wins too, unless the owner chose that headset or another one.
    const headset = newHeadset([], found)
    const pinned = found.find((device) => device.deviceId === stored())
    if (headset && !(pinned && newHeadset([], [pinned]))) await setOutput(headset.deviceId)
  }).catch(() => undefined)
  navigator.mediaDevices.addEventListener('devicechange', () => { void devicesChanged().catch(() => undefined) })
}

async function devicesChanged() {
  const before = outputs
  const after = await listOutputs()
  outputs = after
  if (!before || !context) return
  const headset = newHeadset(before, after)
  if (headset) {
    await setOutput(headset.deviceId)
    return
  }
  const pinned = stored()
  if (pinned && pinned !== 'default' && !after.some((device) => device.deviceId === pinned)) {
    forget()
    await context.setSinkId?.('')
    return
  }
  if (!pinned || pinned === 'default') {
    // Following Windows: open the audio again so it lands on the new default. Never mid-sentence.
    if (playing > 0) return
    const old = context
    context = null
    analyser = null
    gain = null
    graph()
    await old.close().catch(() => undefined)
  }
}

function measure() {
  if (!analyser) return
  const samples = new Uint8Array(analyser.fftSize)
  analyser.getByteTimeDomainData(samples)
  let sum = 0
  for (const sample of samples) {
    const centred = (sample - 128) / 128
    sum += centred * centred
  }
  const level = Math.min(1, Math.sqrt(sum / samples.length) * 3)
  for (const listener of listeners) listener(playing > 0 ? level : 0)
  if (playing === 0 && meter) {
    clearInterval(meter)
    meter = 0
  }
}

/** Subscribe to the loudness of JARVIS's voice, from 0 to 1. Returns an unsubscribe function. */
export function onLevel(listener: (level: number) => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Set the playback volume from 0 to 1. */
export function setVolume(value: number) {
  volume = Math.max(0, Math.min(1, value))
  graph().gain.gain.value = volume
}

export async function listOutputs(): Promise<OutputDevice[]> {
  const devices = await navigator.mediaDevices.enumerateDevices()
  return devices
    .filter((device) => device.kind === 'audiooutput')
    .map((device) => ({ deviceId: device.deviceId, label: device.label || 'Unnamed output' }))
}

/** Route JARVIS's voice to a device chosen by name or id. Returns the device's label. */
export async function setOutput(nameOrId: string): Promise<string> {
  const device = matchOutput(await listOutputs(), nameOrId)
  if (!device) throw new Error('No single speaker matches "' + nameOrId + '".')
  const { context } = graph()
  if (!context.setSinkId) throw new Error('This build cannot choose a speaker.')
  await context.setSinkId(device.deviceId === 'default' ? '' : device.deviceId)
  if (device.deviceId === 'default') forget()
  else try { localStorage.setItem(STORED_OUTPUT, device.deviceId) } catch { /* storage may be unavailable */ }
  return device.label
}

async function restoreOutput() {
  let stored: string | null = null
  try { stored = localStorage.getItem(STORED_OUTPUT) } catch { return }
  if (!stored || stored === 'default') return
  const { context } = graph()
  if (!context.setSinkId || context.sinkId === stored) return
  const outputs = await listOutputs()
  if (outputs.some((device) => device.deviceId === stored)) await context.setSinkId(stored)
}

/** The audio context JARVIS plays through, on the speaker the owner chose. */
export async function audioContext(): Promise<AudioContext> {
  const { context } = graph()
  await restoreOutput().catch(() => undefined)
  return context
}

async function play(bytes: ArrayBuffer, loudness = 1, signal?: AbortSignal): Promise<void> {
  const { context, analyser } = graph()
  if (context.state === 'suspended') await context.resume()
  await restoreOutput().catch(() => undefined)
  const buffer = await context.decodeAudioData(bytes)
  if (signal?.aborted) return
  await new Promise<void>((resolve) => {
    const source = context.createBufferSource()
    // Stopping speech cuts this sentence at once.
    signal?.addEventListener('abort', () => { try { source.stop() } catch { /* not started or already ended */ } }, { once: true })
    source.buffer = buffer
    if (loudness < 1) {
      const quieter = context.createGain()
      quieter.gain.value = loudness
      source.connect(quieter)
      quieter.connect(analyser)
    } else {
      source.connect(analyser)
    }
    source.onended = () => {
      playing -= 1
      measure()
      resolve()
    }
    playing += 1
    // A timer, not animation frames: frames stop when the window is covered, and the voice must still be measured.
    if (!meter) meter = window.setInterval(measure, METER_MS)
    source.start()
  })
}

function decode(base64: string): ArrayBuffer {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes.buffer
}

const speech = createSpeechQueue<ArrayBuffer>({
  synth: async (text) => decode((await request<{ audio_base64: string }>('POST', '/speak', { text })).audio_base64),
  play: (audio, options, signal) => play(audio, options.soft ? 0.5 : 1, signal),
})

/**
 * Say text aloud with JARVIS's local voice, a sentence at a time. Long replies are spoken in brief.
 * `whole` speaks every sentence, for text the agent asked to have read out.
 */
export function speak(text: string, options: { soft?: boolean; whole?: boolean } = {}): Promise<void> {
  return speech.say(text, options)
}

/** Stop talking at once, and drop anything still waiting to be said. */
export function stopSpeaking(): void {
  speech.stop()
}

export function isSpeaking(): boolean {
  return speech.speaking()
}

export function onSpeaking(listener: (speaking: boolean) => void): () => void {
  return speech.subscribe(listener)
}

/** Carry out the actions the agent asked the interface to perform. Returns notes about failures. */
export async function runClientActions(actions: ClientAction[]): Promise<string[]> {
  const problems: string[] = []
  for (const action of actions) {
    try {
      if (action.name === 'speak') await speak(String(action.arguments.text ?? ''), { whole: true })
      else if (action.name === 'set_output_device') await setOutput(String(action.arguments.device ?? ''))
    } catch (cause) {
      problems.push(cause instanceof Error ? cause.message : 'A voice action failed')
    }
  }
  return problems
}
