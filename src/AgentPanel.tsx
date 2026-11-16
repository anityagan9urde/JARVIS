import { useState, type FormEvent } from 'react'
import { Check, Send, X } from 'lucide-react'

import { api } from './api'
import type { AgentMode, AgentResult } from './types'
import { runClientActions } from './voice'

const MODES: { id: AgentMode; label: string; hint: string }[] = [
  { id: 'ask', label: 'Ask', hint: 'JARVIS acts, and checks with you before anything risky' },
  { id: 'plan', label: 'Plan', hint: 'JARVIS only looks, then proposes a plan' },
  { id: 'careful', label: 'Careful', hint: 'JARVIS checks with you before every change' },
]

function describe(value: Record<string, unknown>): string {
  const parts = Object.entries(value).map(([key, item]) => key + ': ' + (typeof item === 'string' ? item : JSON.stringify(item)))
  return parts.join(', ')
}

type Props = {
  text: string
  setText: (value: string) => void
  onChanged: () => Promise<void> | void
  onError: (message: string) => void
}

export default function AgentPanel({ text, setText, onChanged, onError }: Props) {
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState<AgentMode>('ask')
  const [session, setSession] = useState<string | undefined>()
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<AgentResult | null>(null)
  const [notes, setNotes] = useState<string[]>([])

  async function settle(work: Promise<AgentResult>) {
    setBusy(true)
    try {
      const outcome = await work
      setResult(outcome)
      if (outcome.session_id) setSession(outcome.session_id)
      if (outcome.changed) await onChanged()
      setNotes(outcome.client_actions?.length ? await runClientActions(outcome.client_actions) : [])
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Command failed')
    } finally {
      setBusy(false)
    }
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const asked = text.trim()
    if (!asked || busy) return
    setQuestion(asked)
    setText('')
    void settle(api.command(asked, session, mode))
  }

  const approval = result?.approval
  const steps = result?.steps ?? []

  return (
    <>
      {result && (
        <div className="response-block" aria-live="polite">
          <span>You asked: {question}</span>
          {steps.length > 0 && (
            <ul className="agent-steps">
              {steps.map((step, index) => (
                <li key={index} className={step.ok ? '' : 'failed'}>{step.tool}{describe(step.arguments) ? ' (' + describe(step.arguments) + ')' : ''}{step.ok ? '' : ': ' + step.summary}</li>
              ))}
            </ul>
          )}
          {approval ? (
            <div className="agent-approval">
              <p>JARVIS wants to run <strong>{approval.tool}</strong>{describe(approval.arguments) ? ' with ' + describe(approval.arguments) : ''}. {approval.reason}</p>
              <div>
                <button type="button" disabled={busy} onClick={() => void settle(api.answerApproval(approval.id, true))}><Check size={14} /> Approve</button>
                <button type="button" disabled={busy} className="deny" onClick={() => void settle(api.answerApproval(approval.id, false))}><X size={14} /> Deny</button>
              </div>
            </div>
          ) : (
            <p>{result.reply || 'Done.'}</p>
          )}
          {notes.map((note, index) => <p key={index} className="agent-note">{note}</p>)}
        </div>
      )}
      <div className="agent-modes" role="group" aria-label="How JARVIS should work">
        {MODES.map((item) => (
          <button key={item.id} type="button" title={item.hint} aria-pressed={mode === item.id} className={mode === item.id ? 'active' : ''} onClick={() => setMode(item.id)}>{item.label}</button>
        ))}
        {session && <button type="button" title="Forget this conversation and start fresh" onClick={() => { setSession(undefined); setResult(null) }}>New conversation</button>}
      </div>
      <form className="command-form" onSubmit={send}>
        <label className="sr-only" htmlFor="command-input">Command</label>
        <input id="command-input" value={text} onChange={(event) => setText(event.target.value)} placeholder={busy ? 'Working...' : 'Type a command...'} />
        <button disabled={busy || !text.trim()} aria-label="Send command"><Send size={18} /></button>
      </form>
    </>
  )
}
