import { useEffect, useState } from 'react'

import { api } from '../api'
import { gigabytes } from '../format'
import type { MetricPoint } from '../types'
import type { Jarvis } from '../useJarvis'

/** A small trend line. No axes, no frame: just the shape of the last few minutes. */
export function Trend({ points, max }: { points: number[]; max: number }) {
  if (points.length < 2) return null
  const width = 120
  const height = 22
  const path = points
    .map((value, index) => (index === 0 ? 'M' : 'L') + ((index / (points.length - 1)) * width).toFixed(1) + ' ' + (height - 1 - (Math.min(value, max) / max) * (height - 2)).toFixed(1))
    .join(' ')
  return <svg className="trend" viewBox={'0 0 ' + width + ' ' + height} width={width} height={height} aria-hidden="true"><path d={path} /></svg>
}

function useSeries(name: string): number[] {
  const [points, setPoints] = useState<MetricPoint[]>([])
  useEffect(() => {
    let alive = true
    const load = () => { void api.metric(name, 60).then((found) => { if (alive) setPoints(found) }).catch(() => undefined) }
    load()
    const timer = window.setInterval(load, 15000)
    return () => { alive = false; window.clearInterval(timer) }
  }, [name])
  return points.map((point) => point.value)
}

export function Stats({ jarvis }: { jarvis: Jarvis }) {
  const sample = jarvis.ledger?.sample
  const budget = jarvis.ledger?.budget
  const gpuLoad = useSeries('gpu.util')
  const gpuMemory = useSeries('gpu.vram_used_mb')
  const cpu = useSeries('cpu.percent')
  if (!sample) return <div className="view"><h2>This computer</h2><p className="empty">The readings are not available right now.</p></div>
  const gpu = sample.gpu
  const planned = budget ? Object.values(budget.vram_mb).reduce((sum, value) => sum + value, 0) : 0
  return (
    <div className="view">
      <h2>This computer</h2>
      <p className="view-note">Live readings, and how they compare with what JARVIS is allowed to use.</p>
      <dl className="readings">
        {gpu ? (
          <>
            <div><dt>Graphics memory</dt><dd>{gigabytes(gpu.vram_used_mb)} of {gigabytes(gpu.vram_total_mb)} GB</dd><Trend points={gpuMemory} max={gpu.vram_total_mb} /></div>
            <div><dt>Graphics load</dt><dd>{gpu.util}%{gpu.temp_c !== null && ', ' + gpu.temp_c + ' °C'}</dd><Trend points={gpuLoad} max={100} /></div>
          </>
        ) : <div><dt>Graphics card</dt><dd>not readable</dd></div>}
        <div><dt>Processor</dt><dd>{sample.cpu_percent.toFixed(0)}% overall, {sample.worker_cpu_percent.toFixed(1)}% by JARVIS</dd><Trend points={cpu} max={100} /></div>
        <div><dt>Memory</dt><dd>{gigabytes(sample.ram_used_mb)} of {gigabytes(sample.ram_total_mb)} GB, {sample.worker_rss_mb} MB by JARVIS</dd></div>
        <div><dt>Free disk</dt><dd>{sample.disk_free_gb.toFixed(0)} GB</dd></div>
      </dl>
      {budget && (
        <>
          <h3>Budget</h3>
          <dl className="readings">
            {Object.entries(budget.vram_mb).map(([name, value]) => <div key={name}><dt>{name === 'llm' ? 'Language model' : name[0].toUpperCase() + name.slice(1)}</dt><dd>{gigabytes(value)} GB of graphics memory</dd></div>)}
            <div><dt>Total planned</dt><dd>{gigabytes(planned)} GB{gpu ? ' of ' + gigabytes(gpu.vram_total_mb) + ' GB' : ''}</dd></div>
            <div><dt>Processor ceiling</dt><dd>{budget.cpu_percent_avg}% on average{sample.worker_cpu_percent > budget.cpu_percent_avg ? ', over right now' : ''}</dd></div>
          </dl>
        </>
      )}
      <h3>Voice</h3>
      <dl className="readings">
        <div><dt>Hearing</dt><dd>{jarvis.voice ? jarvis.voice.models['whisper-small-en'] + (jarvis.voice.speech.device ? ', running on ' + (jarvis.voice.speech.device === 'cuda' ? 'the graphics card' : 'the processor') : '') : 'unknown'}</dd></div>
        <div><dt>Speaking</dt><dd>{jarvis.voice ? jarvis.voice.models['kokoro-v1'] : 'unknown'}</dd></div>
      </dl>
      {jarvis.voice && Object.values(jarvis.voice.models).some((status) => status === 'missing') && (
        <p><button className="plain-action" onClick={() => void api.prepareVoice().catch(() => undefined)}>Download the voice models now</button></p>
      )}
    </div>
  )
}
