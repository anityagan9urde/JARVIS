import { useEffect, useRef, useState } from 'react'

import { presence } from '../presence'
import { start } from './renderer'

const MOOD_WORDS = {
  idle: 'JARVIS is idle',
  listening: 'JARVIS is listening',
  thinking: 'JARVIS is thinking',
  speaking: 'JARVIS is speaking',
  alert: 'JARVIS needs your attention',
} as const

/** The orb. It draws the shared presence state; it holds no state of its own. */
export default function Orb({ className = '' }: { className?: string }) {
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [fallback, setFallback] = useState(false)
  const [mood, setMood] = useState(presence.get().mood)

  useEffect(() => {
    const element = canvas.current
    const holder = wrap.current
    if (!element || !holder) return undefined

    const size = () => {
      const scale = Math.min(window.devicePixelRatio || 1, 1.5)
      const box = holder.getBoundingClientRect()
      element.width = Math.max(64, Math.round(box.width * scale))
      element.height = Math.max(64, Math.round(box.height * scale))
    }
    size()
    const observer = new ResizeObserver(size)
    observer.observe(holder)

    const renderer = start(element, () => presence.get())
    setFallback(!renderer.ok)

    // The glow behind the orb and around the page follows loudness directly, without a React render.
    const paint = (value: { mood: string; level: number }) => {
      holder.style.setProperty('--level', value.level.toFixed(3))
      holder.dataset.mood = value.mood
      document.documentElement.style.setProperty('--orb-level', value.level.toFixed(3))
      document.documentElement.dataset.mood = value.mood
      setMood(value.mood as typeof mood)
    }
    paint(presence.get())
    const stop = presence.subscribe(paint)

    return () => {
      stop()
      observer.disconnect()
      renderer.stop()
    }
  }, [])

  return (
    <div ref={wrap} className={'orb ' + className + (fallback ? ' orb-fallback' : '')} role="img" aria-label={MOOD_WORDS[mood]}>
      <div className="orb-glow" aria-hidden="true" />
      <canvas ref={canvas} aria-hidden="true" />
    </div>
  )
}
