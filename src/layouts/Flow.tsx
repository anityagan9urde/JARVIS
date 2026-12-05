import { useEffect, useRef } from 'react'
import CommandLine from '../CommandLine'
import { Markdown } from '../FormattedText'
import { TurnOff } from '../TurnOff'
import type { Parsed, View } from '../commands'
import { VIEWS } from '../commands'
import type { Mode } from '../conversation'
import { describeArguments } from '../format'
import Orb from '../orb/Orb'
import { conversation, layout, showing, voiceOn } from '../session'
import { api } from '../api'
import { perceptionState } from '../session'
import { useConversation, usePerception, useVoiceOn, type Jarvis } from '../useJarvis'
import { VIEW_NAMES, ViewContent } from '../views'
import { TodayGlance } from '../views/Tasks'

type Props = {
  jarvis: Jarvis
  view: View | null
  mode: Mode
  setMode: (mode: Mode) => void
  onLocal: (command: Extract<Parsed, { kind: 'local' }>) => void
}

const MODE_WORDS: Record<Mode, string> = {
  ask: 'I act, and check with you before anything risky',
  plan: 'I only look, then propose a plan',
  careful: 'I check with you before every change',
}
const NEXT_MODE: Record<Mode, Mode> = { ask: 'plan', plan: 'careful', careful: 'ask' }

/** What JARVIS and the owner last said, with the work JARVIS did in between. */
function Talk() {
  const state = useConversation()
  const entries = state.entries.slice(-3)
  const latest = entries.at(-1)
  if (!latest) return <div className="talk talk-empty"><p>I'm here.</p></div>
  const steps = state.busy && latest.pending ? state.liveSteps : latest.steps
  return (
    <div className="talk" aria-live="polite">
      {entries.slice(0, -1).map((entry) => (
        <div key={entry.id} className="talk-past"><p className="talk-asked">{entry.asked}</p><Markdown className="talk-reply" text={entry.error || entry.reply} /></div>
      ))}
      <p className="talk-asked">{latest.asked}</p>
      {steps.length > 0 && (
        <ul className="talk-steps">
          {steps.map((step, index) => (
            <li key={index} className={step.ok ? '' : 'failed'}>{step.tool.replace(/_/g, ' ')}{describeArguments(step.arguments) ? ': ' + describeArguments(step.arguments) : ''}{step.ok ? '' : '. ' + step.summary}</li>
          ))}
        </ul>
      )}
      {latest.pending && (
        <Markdown className="talk-reply live" text={state.liveText || (state.phase === 'tool' && state.tool ? 'Using ' + state.tool.replace(/_/g, ' ') : '')}>
          <span className="caret" aria-hidden="true" />
        </Markdown>
      )}
      {latest.approval && (
        <div className="talk-approval">
          <p>I'd like to {latest.approval.tool.replace(/_/g, ' ')}{describeArguments(latest.approval.arguments) ? ' (' + describeArguments(latest.approval.arguments) + ')' : ''}. {latest.approval.reason}</p>
          <p><button onClick={() => void conversation.answer(true)}>Approve</button><button className="quiet" onClick={() => void conversation.answer(false)}>Deny</button></p>
        </div>
      )}
      {!latest.pending && !latest.approval && latest.reply && <Markdown className="talk-reply" text={latest.reply} />}
      {latest.error && <p className="problem" role="alert">{latest.error}</p>}
    </div>
  )
}

/** Scrolls the conversation, following new text unless the owner has scrolled up to read. */
function TalkPanel() {
  const panel = useRef<HTMLElement>(null)
  const following = useRef(true)
  useEffect(() => {
    const element = panel.current
    if (!element) return
    const toBottom = () => { if (following.current) element.scrollTop = element.scrollHeight }
    const onScroll = () => { following.current = element.scrollHeight - element.scrollTop - element.clientHeight < 40 }
    const mutations = new MutationObserver(toBottom)
    mutations.observe(element, { childList: true, subtree: true, characterData: true })
    element.addEventListener('scroll', onScroll, { passive: true })
    toBottom()
    return () => { mutations.disconnect(); element.removeEventListener('scroll', onScroll) }
  }, [])
  const latestId = useConversation().entries.at(-1)?.id
  useEffect(() => {
    following.current = true
    if (panel.current) panel.current.scrollTop = panel.current.scrollHeight
  }, [latestId])
  return <section ref={panel} className="flow-talk" aria-label="Conversation"><Talk /></section>
}

export default function Flow({ jarvis, view, mode, setMode, onLocal }: Props) {
  const voice = useVoiceOn()
  const watching = usePerception()
  const live = Boolean(watching?.running && !watching.paused)
  return (
    <div className="flow" data-showing={view ? 'yes' : 'no'}>
      <header className="flow-top">
        <span className="wordmark">Jarvis</span>
        <nav aria-label="Views">
          {VIEWS.map((item) => (
            <button key={item} aria-pressed={view === item} onClick={() => showing.set(view === item ? null : item)}>{VIEW_NAMES[item]}</button>
          ))}
        </nav>
        <div className="flow-settings">
          <button title={MODE_WORDS[mode]} onClick={() => setMode(NEXT_MODE[mode])}>{mode === 'ask' ? 'Acting' : mode === 'plan' ? 'Planning only' : 'Asking first'}</button>
          {watching?.running && (
            <button className={live ? 'watching-on' : ''} title="Ctrl+Alt+P pauses or resumes from anywhere"
              onClick={() => void api.perceptionToggle().then(perceptionState.set).catch(() => undefined)}>{live ? 'Watching' : 'Not watching'}</button>
          )}
          <button aria-pressed={voice === 'on'} onClick={() => voiceOn.set(voice === 'on' ? 'off' : 'on')}>{voice === 'on' ? 'Voice on' : 'Voice off'}</button>
          <button title="Switch to the engine layout (F2)" onClick={() => layout.set('engine')}>Engine</button>
          <TurnOff />
          <time>{jarvis.clock.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</time>
        </div>
      </header>

      <main className="flow-content" key={view ?? 'glance'}>
        {view ? <ViewContent view={view} jarvis={jarvis} /> : <TodayGlance jarvis={jarvis} />}
      </main>

      <div className="flow-orb"><Orb /></div>

      <TalkPanel />

      <footer className="flow-command">
        {jarvis.notice && <p className="flow-notice" role="status">{jarvis.notice} <button onClick={() => jarvis.setNotice('')}>Dismiss</button></p>}
        {jarvis.error && <p className="problem" role="alert">{jarvis.error} <button onClick={() => jarvis.setError('')}>Dismiss</button></p>}
        <CommandLine mode={mode} onLocal={onLocal} onError={jarvis.setError} />
      </footer>
    </div>
  )
}
