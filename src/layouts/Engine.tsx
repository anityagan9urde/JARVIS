import { useEffect, useRef, useSyncExternalStore } from 'react'

import CommandLine from '../CommandLine'
import { Markdown } from '../FormattedText'
import type { Parsed, View } from '../commands'
import type { Mode } from '../conversation'
import { clockLabel, describeArguments, gigabytes } from '../format'
import { presence } from '../presence'
import { conversation } from '../session'
import { useConversation, useHealth, usePerception, useVoiceOn, type Jarvis } from '../useJarvis'
import { ViewContent } from '../views'

type Props = {
  jarvis: Jarvis
  view: View | null
  mode: Mode
  onLocal: (command: Extract<Parsed, { kind: 'local' }>) => void
}

function Services({ jarvis, mode }: { jarvis: Jarvis; mode: Mode }) {
  const state = useConversation()
  const voice = useVoiceOn()
  const watching = usePerception()
  const health = useHealth()
  const healthToday = health?.trends[health.trends.length - 1]
  const system = jarvis.system
  const hearing = jarvis.voice?.models['whisper-small-en'] ?? 'unknown'
  const speaking = jarvis.voice?.models['kokoro-v1'] ?? 'unknown'
  const rows: [string, string, string][] = [
    ['worker', jarvis.ledger ? 'up' : 'down', jarvis.ledger ? 'cpu ' + jarvis.ledger.sample.worker_cpu_percent.toFixed(1) + '%  rss ' + jarvis.ledger.sample.worker_rss_mb + 'M' : 'not responding'],
    ['model', system?.ollama === 'online' ? (system.model_installed ? 'ready' : 'missing') : 'down', system?.model ?? 'ollama is not running'],
    ['agent', state.busy ? state.phase : state.waiting ? 'approval' : 'idle', 'mode ' + mode + (state.tool ? '  tool ' + state.tool : '') + '  queued ' + state.queued.length],
    ['hearing', hearing, jarvis.voice?.speech.device ? 'whisper small on ' + jarvis.voice.speech.device : 'whisper small, not loaded'],
    ['voice', speaking, 'kokoro on cpu, replies spoken: ' + voice],
    ['weather', jarvis.weather?.at ? (jarvis.weather.air_is_old ? 'stale' : 'ok') : 'waiting', jarvis.weather?.at
      ? Object.entries(jarvis.weather.sources).map(([name, item]) => name + ' ' + (item.status === 'ok' ? (item.count ?? 'ok') : item.status)).join('  ')
      : 'no refresh yet'],
    ['camera', watching ? (watching.running ? (watching.paused ? 'paused' : watching.camera) : 'off') : 'unknown', watching?.running
      ? (watching.face ? 'face' + (watching.owner ? ' (owner)' : watching.owner === false ? ' (someone else)' : '') : 'no face') + '  mood ' + (watching.mood?.state ?? 'none') + '  cpu ' + (watching.cpu_percent ?? 0).toFixed(1) + '%  restarts ' + watching.crashes
      : 'ctrl+alt+p pauses'],
    ['health', health ? (health.alarm ? 'alarm' : health.fall ? 'asking' : health.armed ? 'armed' : 'ok') : 'unknown', health
      ? 'desk ' + (healthToday?.sitting_minutes ?? 0) + 'm  reminders ' + (healthToday?.nudges ?? 0) + '  checks on ' + health.checks.filter((check) => check.on).length + '/' + health.checks.length + '  ctrl+alt+s stops alarm'
      : ''],
    ['codex', system?.codex_available ? 'present' : 'absent', 'cloud, runs only from a mission'],
  ]
  return (
    <table className="grid" aria-label="Services">
      <thead><tr><th>service</th><th>state</th><th>detail</th></tr></thead>
      <tbody>{rows.map(([name, status, detail]) => <tr key={name} data-state={status}><td>{name}</td><td>{status}</td><td>{detail}</td></tr>)}</tbody>
    </table>
  )
}

function Stream() {
  const state = useConversation()
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [state.entries, state.liveText, state.liveSteps])
  if (!state.entries.length) return <p className="dim">no turns yet. type below, or :show tasks</p>
  return (
    <div className="stream" aria-live="polite">
      {state.entries.map((entry) => {
        const steps = entry.pending && state.busy ? state.liveSteps : entry.steps
        return (
          <div key={entry.id} className="turn">
            <p><span className="who you">you</span>{entry.asked}</p>
            {steps.map((step, index) => (
              <p key={index} className={step.ok ? 'call' : 'call failed'}><span className="who">call</span>{step.tool}({describeArguments(step.arguments)}) {step.ok ? 'ok' : '-> ' + step.summary}{step.seconds ? '  ' + step.seconds.toFixed(2) + 's' : ''}</p>
            ))}
            {entry.pending && <div className="said"><span className="who">jarvis</span><Markdown text={state.liveText}><span className="caret" aria-hidden="true" /></Markdown></div>}
            {entry.approval && (
              <p className="approval"><span className="who">wait</span>{entry.approval.tool}({describeArguments(entry.approval.arguments)}) needs approval. <button onClick={() => void conversation.answer(true)}>:approve</button> <button onClick={() => void conversation.answer(false)}>:deny</button></p>
            )}
            {!entry.pending && entry.reply && <div className="said"><span className="who">jarvis</span><Markdown text={entry.reply} /></div>}
            {entry.error && <p className="failed"><span className="who">error</span>{entry.error}</p>}
          </div>
        )
      })}
      <div ref={end} />
    </div>
  )
}

export default function Engine({ jarvis, view, mode, onLocal }: Props) {
  const mood = useSyncExternalStore(presence.subscribe, () => presence.get().mood)
  const sample = jarvis.ledger?.sample
  const gpu = sample?.gpu
  return (
    <div className="engine">
      <header className="engine-top">
        <span className="mark" data-mood={mood} aria-label={'JARVIS is ' + mood} role="img" />
        <span>jarvis</span>
        <span>{jarvis.system?.model ?? 'no model'}</span>
        <span>gpu {gpu ? gigabytes(gpu.vram_used_mb) + '/' + gigabytes(gpu.vram_total_mb) + 'G ' + gpu.util + '%' : 'n/a'}</span>
        <span>cpu {sample ? sample.cpu_percent.toFixed(0) + '%' : 'n/a'}</span>
        <span>ram {sample ? gigabytes(sample.ram_used_mb) + '/' + gigabytes(sample.ram_total_mb) + 'G' : 'n/a'}</span>
        <span>air {jarvis.weather?.air.india_aqi ?? 'n/a'}</span>
        <span>{mood}</span>
        <span className="right">{clockLabel(jarvis.clock.toISOString())}  F2 flow</span>
      </header>

      <section className="engine-services"><Services jarvis={jarvis} mode={mode} /></section>

      <section className="engine-stream" aria-label="Conversation">
        <h2>turns</h2>
        <Stream />
      </section>

      <section className="engine-side" aria-label={view ?? 'tasks'}>
        <ViewContent view={view ?? 'tasks'} jarvis={jarvis} />
        {view === null && jarvis.data.events.length > 0 && (
          <>
            <h3>changes</h3>
            <ul className="log">{jarvis.data.events.slice(0, 8).map((item) => <li key={item.id}><time>{clockLabel(item.created_at)}</time>{item.summary}</li>)}</ul>
          </>
        )}
      </section>

      <footer className="engine-command">
        {jarvis.error && <p className="failed" role="alert">error  {jarvis.error} <button onClick={() => jarvis.setError('')}>dismiss</button></p>}
        <CommandLine mode={mode} onLocal={onLocal} onError={jarvis.setError} prompt=">" placeholder="say something, or :show tasks  :mode plan  :flow  (tab completes)" />
      </footer>
    </div>
  )
}
