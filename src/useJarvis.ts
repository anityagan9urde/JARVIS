import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react'

import { api } from './api'
import { conversation, layout, onDataChanged, onNotice, showing, voiceOn } from './session'
import type { AppState, Ledger, SystemStatus, VoiceStatus } from './types'

const emptyState: AppState = { goals: [], tasks: [], missions: [], runs: [], events: [] }

/** Everything the interface reads from the worker, kept fresh. */
export function useJarvis() {
  const [data, setData] = useState<AppState>(emptyState)
  const [system, setSystem] = useState<SystemStatus | null>(null)
  const [ledger, setLedger] = useState<Ledger | null>(null)
  const [voice, setVoice] = useState<VoiceStatus | null>(null)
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

  useEffect(() => {
    void refresh()
    refreshSystem()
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
    }
  }, [refresh, refreshSystem])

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

  return { data, system, ledger, voice, error, setError, clock, refresh, action, openTasks, upcoming }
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
