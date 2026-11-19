import { useCallback, useEffect, useState } from 'react'

import type { Parsed, View } from './commands'
import type { Mode } from './conversation'
import { AlarmBanner } from './AlarmBanner'
import Engine from './layouts/Engine'
import Flow from './layouts/Flow'
import { conversation, layout, showing, voiceOn } from './session'
import { useJarvis, useLayout, useShowing } from './useJarvis'
import { isSpeaking, stopSpeaking } from './voice'

export default function App() {
  const jarvis = useJarvis()
  const current = useLayout()
  const view = useShowing()
  const [mode, setMode] = useState<Mode>('ask')

  const onLocal = useCallback((command: Extract<Parsed, { kind: 'local' }>) => {
    switch (command.name) {
      case 'flow': layout.set('flow'); break
      case 'engine': layout.set('engine'); break
      case 'show': showing.set(command.argument as View); break
      case 'hide': showing.set(null); break
      case 'approve': void conversation.answer(true); break
      case 'deny': void conversation.answer(false); break
      case 'new': conversation.reset(); break
      case 'off': void window.jarvis?.quit?.(); break
      case 'mode': setMode(command.argument as Mode); break
      case 'voice': voiceOn.set(command.argument as 'on' | 'off'); break
    }
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'F2') {
        event.preventDefault()
        layout.set(layout.get() === 'flow' ? 'engine' : 'flow')
      } else if (event.key === 'Escape' && isSpeaking()) {
        stopSpeaking()  // Esc first stops JARVIS talking; a second Esc closes the view
      } else if (event.key === 'Escape' && showing.get() && !(event.target instanceof HTMLTextAreaElement)) {
        showing.set(null)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.layout = current
  }, [current])

  return (
    <>
      {current === 'engine'
        ? <Engine jarvis={jarvis} view={view} mode={mode} onLocal={onLocal} />
        : <Flow jarvis={jarvis} view={view} mode={mode} setMode={setMode} onLocal={onLocal} />}
      <AlarmBanner />
    </>
  )
}
