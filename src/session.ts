// Wires the conversation to the worker, the voice and the shared presence state.
// One instance for the whole window.

import { api } from './api'
import type { View } from './commands'
import { VIEWS } from './commands'
import { createConversation, type TurnResult } from './conversation'
import { FEELING_MS, feelingMood } from './feelings'
import { presence } from './presence'
export { gazeFor } from './gaze'
import { onLevel, runClientActions, speak } from './voice'

type Listener<T> = (value: T) => void

function stored(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Storage may be unavailable; the setting then lasts for this run only.
  }
}

/** A tiny observable setting that survives restarts. */
function setting<T extends string>(key: string, fallback: T) {
  let value = stored(key, fallback) as T
  const listeners = new Set<Listener<T>>()
  return {
    get: () => value,
    set(next: T) {
      if (next === value) return
      value = next
      store(key, next)
      for (const listener of [...listeners]) listener(value)
    },
    subscribe(listener: Listener<T>) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}

export const layout = setting<'flow' | 'engine'>('jarvis.layout', 'flow')

// What the webcam pipeline sees, shared by the Watching view, the indicators and the eye.
type Seen = import('./types').PerceptionState
let seen: Seen | null = null
const seenListeners = new Set<Listener<Seen | null>>()
export const perceptionState = {
  get: () => seen,
  set(next: Seen) {
    seen = next
    for (const listener of [...seenListeners]) listener(seen)
  },
  subscribe(listener: Listener<Seen | null>) {
    seenListeners.add(listener)
    return () => { seenListeners.delete(listener) }
  },
}

// The health module's state: alarm, fall question, nudges, checks. Shared by the alarm banner and the Health view.
type Wellbeing = import('./types').HealthView
let wellbeing: Wellbeing | null = null
const wellbeingListeners = new Set<Listener<Wellbeing | null>>()
export const healthState = {
  get: () => wellbeing,
  set(next: Wellbeing) {
    wellbeing = next
    for (const listener of [...wellbeingListeners]) listener(wellbeing)
  },
  subscribe(listener: Listener<Wellbeing | null>) {
    wellbeingListeners.add(listener)
    return () => { wellbeingListeners.delete(listener) }
  },
}

// The latest weather report, shared so the weather view, the resting screen and Engine agree.
type Report = import('./types').WeatherReport
let report: Report | null = null
const reportListeners = new Set<Listener<Report | null>>()
export const weatherReport = {
  get: () => report,
  set(next: Report) {
    report = next
    for (const listener of [...reportListeners]) listener(report)
  },
  subscribe(listener: Listener<Report | null>) {
    reportListeners.add(listener)
    return () => { reportListeners.delete(listener) }
  },
}
export const voiceOn = setting<'on' | 'off'>('jarvis.voice', 'off')

// What the interface is showing beside the orb. Null means nothing: the orb rests in the centre.
let shown: View | null = null
const shownListeners = new Set<Listener<View | null>>()
export const showing = {
  get: () => shown,
  set(view: View | null) {
    if (view === shown) return
    shown = view
    for (const listener of [...shownListeners]) listener(shown)
  },
  subscribe(listener: Listener<View | null>) {
    shownListeners.add(listener)
    return () => { shownListeners.delete(listener) }
  },
}

// Notes for the owner that are not part of the conversation, such as a speaker that could not be found.
let noticeListeners = new Set<Listener<string>>()
export function onNotice(listener: Listener<string>) {
  noticeListeners.add(listener)
  return () => { noticeListeners.delete(listener) }
}
function notice(text: string) {
  for (const listener of [...noticeListeners]) listener(text)
}

let changed: () => void = () => undefined
/** Called when the agent changed tasks, goals or missions, so views can reload. */
export function onDataChanged(callback: () => void) {
  changed = callback
}
export function dataChanged() {
  changed()
}

async function afterTurn(result: TurnResult) {
  if (result.changed) changed()
  const actions = result.client_actions ?? []
  let spoke = false
  for (const action of actions) {
    if (action.name === 'show') {
      const view = String(action.arguments.view ?? '')
      if ((VIEWS as readonly string[]).includes(view)) showing.set(view as View)
    }
    if (action.name === 'speak') spoke = true
    if (action.name === 'express') {
      // The head moves in the room; the orb and the corner eye show the same feeling for a moment.
      const look = feelingMood(String(action.arguments.feeling ?? ''))
      presence.set(look)
      window.setTimeout(() => presence.set({ mood: 'idle', level: 0 }), FEELING_MS)
    }
  }
  const problems = await runClientActions(actions.filter((action) => action.name !== 'show'))
  for (const problem of problems) notice(problem)
  if (!spoke && voiceOn.get() === 'on' && result.reply) {
    speak(result.reply).catch((cause) => notice(cause instanceof Error ? cause.message : 'The voice is unavailable.'))
  }
}

export const conversation = createConversation({
  createSession: async () => (await api.createSession()).id,
  turn: (text, session, mode) => api.turn(text, session, mode),
  live: (session) => api.live(session),
  answer: (id, approve) => api.answerApproval(id, approve),
  every: (callback) => {
    const timer = window.setInterval(() => { void callback() }, 220)
    return () => window.clearInterval(timer)
  },
  onResult: (result) => { void afterTurn(result) },
})

// Presence follows the conversation and the voice.
conversation.subscribe((state) => {
  presence.input({ busy: state.busy })
  presence.set({
    attention: state.waiting,
    note: state.busy ? (state.phase === 'tool' && state.tool ? state.tool.replace(/_/g, ' ') : 'thinking') : state.waiting ? 'waiting for you' : '',
  })
})

let quiet = 0
onLevel((level) => {
  presence.set({ level })
  if (level > 0.004) {
    window.clearTimeout(quiet)
    quiet = 0
    presence.input({ speaking: true })
  } else if (!quiet) {
    // Gaps between words are not silence. Speech ends after a short hold.
    quiet = window.setTimeout(() => {
      quiet = 0
      presence.input({ speaking: false })
    }, 450)
  }
})

// The corner eye lives in another window. Send it the same state, at most twelve times a second.
let lastSent = 0
let pendingSend = 0
presence.subscribe((value) => {
  const send = () => {
    pendingSend = 0
    lastSent = performance.now()
    const current = presence.get()
    window.jarvis?.presence?.({ mood: current.mood, level: current.level, attention: current.attention, look: current.look })
  }
  const wait = 80 - (performance.now() - lastSent)
  if (wait <= 0 || value.level === 0) send()
  else if (!pendingSend) pendingSend = window.setTimeout(send, wait)
})

export function setListening(active: boolean) {
  presence.input({ listening: active })
}
