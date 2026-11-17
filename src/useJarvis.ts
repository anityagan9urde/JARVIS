import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react'

import { api } from './api'
import { conversation, layout, onDataChanged, onNotice, showing, voiceOn, weatherReport } from './session'
import type { AppState, Ledger, SystemStatus, VoiceStatus } from './types'
import { speak } from './voice'

const emptyState: AppState = { goals: [], tasks: [], missions: [], runs: [], events: [] }

/** Everything the interface reads from the worker, kept fresh. */
export function useJarvis() {
  const [data, setData] = useState<AppState>(emptyState)
  const [system, setSystem] = useState<SystemStatus | null>(null)
  const [ledger, setLedger] = useState<Ledger | null>(null)
  const [voice, setVoice] = useState<VoiceStatus | null>(null)
  const weather = useSyncExternalStore(weatherReport.subscribe, weatherReport.get)
  const [error, setError] = useState('')
  const [clock, setClock] = useState(new Date())

  const refresh = useCallback(async () => {
    try {
      setData(await api.state())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'JARVIS data is unavailable')
    }
  }, [])

  const refreshSystem = useCallback(() => {
    void api.system().then(setSystem).catch(() => setSystem(null))
    void api.ledger().then(setLedger).catch(() => setLedger(null))
    void api.voice().then(setVoice).catch(() => setVoice(null))
  }, [])

  // Weather alerts are spoken once each, when the voice is on.
  const refreshWeather = useCallback(() => {
    void api.weather().then((report) => {
      weatherReport.set(report)
      let seen: string[] = []
      try { seen = JSON.parse(localStorage.getItem('jarvis.seenAlerts') || '[]') } catch { seen = [] }
      const fresh = report.alerts.filter((alert) => !seen.includes(alert.id))
      if (fresh.length) {
        try { localStorage.setItem('jarvis.seenAlerts', JSON.stringify([...seen, ...fresh.map((alert) => alert.id)].slice(-50))) } catch { /* storage may be unavailable */ }
        if (voiceOn.get() === 'on' && seen.length) for (const alert of fresh) void speak(alert.text).catch(() => undefined)
      }
    }).catch(() => undefined)
  }, [])

  useEffect(() => {
    void refresh()
    refreshSystem()
    refreshWeather()
    const weatherTimer = window.setInterval(refreshWeather, 5 * 60 * 1000)
    // The worker's first refresh lands a few seconds after start; pick it up early.
    const firstWeather = window.setTimeout(refreshWeather, 20 * 1000)
    onDataChanged(() => { void refresh() })
    const stopNotices = onNotice(setError)
    const dataTimer = window.setInterval(() => { void refresh() }, 10000)
    const clockTimer = window.setInterval(() => setClock(new Date()), 15000)
    const systemTimer = window.setInterval(refreshSystem, 5000)
    return () => {
      stopNotices()
      window.clearInterval(dataTimer)
      window.clearInterval(clockTimer)
      window.clearInterval(systemTimer)
      window.clearInterval(weatherTimer)
      window.clearTimeout(firstWeather)
    }
  }, [refresh, refreshSystem, refreshWeather])

  /** Run a change, reload, and report failure in words. Returns whether it worked. */
  const action = useCallback(async (operation: () => Promise<unknown>) => {
    try {
      await operation()
      await refresh()
      setError('')
      return true
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'That did not work')
      return false
    }
  }, [refresh])

  const openTasks = useMemo(() => data.tasks.filter((task) => task.status === 'open'), [data.tasks])
  const upcoming = useMemo(() => data.missions.filter((mission) => mission.status === 'scheduled'), [data.missions])

  return { data, system, ledger, voice, weather, error, setError, clock, refresh, action, openTasks, upcoming }
}

export type Jarvis = ReturnType<typeof useJarvis>

export function useConversation() {
  return useSyncExternalStore(conversation.subscribe, conversation.get)
}

export function useLayout() {
  return useSyncExternalStore(layout.subscribe, layout.get)
}

export function useShowing() {
  return useSyncExternalStore(showing.subscribe, showing.get)
}

export function useVoiceOn() {
  return useSyncExternalStore(voiceOn.subscribe, voiceOn.get)
}
