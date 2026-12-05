import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Mic } from 'lucide-react'

import { complete, parse, type Parsed } from './commands'
import type { Mode } from './conversation'
import { record, TAP_HINT, type Recording } from './mic'
import { useSpeaking } from './useSpeaking'
import { stopSpeaking } from './voice'
import { api } from './api'
import { conversation, healthState, setListening } from './session'
import { useConversation } from './useJarvis'

type Props = {
  mode: Mode
  onLocal: (command: Extract<Parsed, { kind: 'local' }>) => void
  onError: (message: string) => void
  prompt?: string
  placeholder?: string
}

const HISTORY = 50

/** Where the owner talks to JARVIS: type, or hold the microphone. */
export default function CommandLine({ mode, onLocal, onError, prompt, placeholder }: Props) {
  const state = useConversation()
  const [text, setText] = useState('')
  const [hearing, setHearing] = useState<'off' | 'recording' | 'transcribing'>('off')
  const input = useRef<HTMLInputElement>(null)
  const history = useRef<string[]>([])
  const cursor = useRef(-1)
  const recording = useRef<Recording | null>(null)
  const speaking = useSpeaking()
  const released = useRef(false)
  const suggestions = text.startsWith(':') ? complete(text).filter((item) => item.trim() !== text.trim()) : []

  useEffect(() => {
    const focus = (event: globalThis.KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        input.current?.focus()
      }
    }
    window.addEventListener('keydown', focus)
    return () => window.removeEventListener('keydown', focus)
  }, [])

  function submit(value: string) {
    const parsed = parse(value)
    if (parsed.kind === 'say' && !parsed.text) return
    history.current = [value.trim(), ...history.current.filter((item) => item !== value.trim())].slice(0, HISTORY)
    cursor.current = -1
    setText('')
    stopSpeaking()  // a new request makes the old answer moot
    if (parsed.kind === 'local') onLocal(parsed)
    else if (healthState.get()?.fall) {
      // While JARVIS is asking whether you are all right, an answer goes there first.
      const text = parsed.text
      void api.healthReply(text).then((result) => { if (!result.answered) void conversation.send(text, mode) })
        .catch(() => { void conversation.send(text, mode) })
    } else void conversation.send(parsed.text, mode)
  }

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault()
      submit(text)
    } else if (event.key === 'Tab' && suggestions.length) {
      event.preventDefault()
      setText(suggestions[0])
    } else if (event.key === 'ArrowUp' && history.current.length) {
      event.preventDefault()
      cursor.current = Math.min(cursor.current + 1, history.current.length - 1)
      setText(history.current[cursor.current])
    } else if (event.key === 'ArrowDown' && cursor.current >= 0) {
      event.preventDefault()
      cursor.current -= 1
      setText(cursor.current >= 0 ? history.current[cursor.current] : '')
    }
  }

  async function startTalking() {
    if (hearing !== 'off') return
    stopSpeaking()  // you are talking now: JARVIS stops
    try {
      setHearing('recording')
      setListening(true)
      released.current = false
      const started = await record()
      if (released.current) {
        // The button was let go before the microphone was ready: end it now instead of recording on.
        await started.stop().catch(() => '')
        setHearing('off')
        setListening(false)
        onError(TAP_HINT)
        return
      }
      recording.current = started
    } catch (cause) {
      setHearing('off')
      setListening(false)
      onError(cause instanceof Error ? cause.message : 'The microphone is unavailable.')
    }
  }

  async function stopTalking() {
    const current = recording.current
    recording.current = null
    if (!current) {
      released.current = true
      return
    }
    setHearing('transcribing')
    setListening(false)
    try {
      const heard = await current.stop()
      if (heard) submit(heard)
      else onError('I did not catch that.')
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Transcription failed.')
    } finally {
      setHearing('off')
    }
  }

  const waiting = state.queued.length
  const hint = hearing === 'recording' ? 'Listening. Release to send.'
    : hearing === 'transcribing' ? 'Working out what you said.'
    : state.busy ? (waiting ? 'Working. ' + waiting + ' more waiting.' : 'Working. You can keep typing.')
    : placeholder ?? 'Ask, or tell me what to do'

  return (
    <div className="command" data-hearing={hearing}>
      {prompt && <span className="command-prompt" aria-hidden="true">{prompt}</span>}
      <label className="sr-only" htmlFor="command-input">Talk to JARVIS</label>
      <input
        id="command-input" ref={input} value={text} autoComplete="off" spellCheck={false}
        onChange={(event) => { setText(event.target.value); cursor.current = -1 }}
        onKeyDown={onKey} placeholder={hint}
      />
      {speaking && (
        <button type="button" className="stop-talking" onClick={stopSpeaking} title="Stop talking (Esc)">Stop talking</button>
      )}
      <button
        type="button" className="command-mic" aria-label="Hold to talk" aria-pressed={hearing === 'recording'}
        onPointerDown={(event) => { event.currentTarget.setPointerCapture(event.pointerId); void startTalking() }}
        onPointerUp={() => void stopTalking()} onPointerCancel={() => void stopTalking()}
        onKeyDown={(event) => { if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) { event.preventDefault(); void startTalking() } }}
        onKeyUp={(event) => { if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); void stopTalking() } }}
      ><Mic size={17} strokeWidth={1.6} /></button>
      {suggestions.length > 0 && (
        <ul className="command-suggestions" aria-label="Commands">
          {suggestions.slice(0, 7).map((item) => (
            <li key={item}><button type="button" onClick={() => { setText(item); input.current?.focus() }}>{item}</button></li>
          ))}
        </ul>
      )}
    </div>
  )
}
