import { useEffect, useRef, useState } from 'react'

import { api } from '../api'
import type { AirField, SatelliteImage } from '../types'
import { bandColour, homePosition, sample, step, type Particle } from '../weather/fieldMath'

type Layer = 'air' | 'aerosol' | 'none'

const COUNT = 700

function loadImage(source: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('The picture could not be read.'))
    image.src = source
  })
}

/** The region around home: NASA's picture, air quality as colour, and the wind as moving light. */
export default function AirMap({ home }: { home: { lat: number; lon: number } | null }) {
  const wrap = useRef<HTMLDivElement>(null)
  const ground = useRef<HTMLCanvasElement>(null)
  const trails = useRef<HTMLCanvasElement>(null)
  const [field, setField] = useState<AirField | null>(null)
  const [picture, setPicture] = useState<SatelliteImage | null>(null)
  const [aerosol, setAerosol] = useState<SatelliteImage | null>(null)
  const [layer, setLayer] = useState<Layer>('air')
  const [problem, setProblem] = useState('')

  useEffect(() => {
    let alive = true
    api.airField().then((value) => { if (alive) setField(value) }).catch((cause) => { if (alive) setProblem(cause instanceof Error ? cause.message : 'The map is unavailable.') })
    api.satellite('true_colour').then((value) => { if (alive) setPicture(value) }).catch(() => undefined)
    api.satellite('aerosol').then((value) => { if (alive) setAerosol(value) }).catch(() => undefined)
    return () => { alive = false }
  }, [])

  // The still layers: the picture, then air quality or aerosol, then home.
  useEffect(() => {
    const canvas = ground.current
    const holder = wrap.current
    if (!canvas || !holder || !field) return
    let alive = true
    const draw = async () => {
      const size = Math.round(holder.getBoundingClientRect().width)
      canvas.width = size
      canvas.height = size
      const context = canvas.getContext('2d')
      if (!context) return
      context.clearRect(0, 0, size, size)
      if (picture) {
        const image = await loadImage(picture.image).catch(() => null)
        if (!alive) return
        if (image) {
          context.globalAlpha = 0.95
          context.drawImage(image, 0, 0, size, size)
          context.globalAlpha = 1
        }
      }
      if (layer === 'air') {
        const cells = 48
        const small = document.createElement('canvas')
        small.width = cells
        small.height = cells
        const paint = small.getContext('2d')
        if (paint) {
          for (let row = 0; row < cells; row += 1) {
            for (let col = 0; col < cells; col += 1) {
              const colour = bandColour(sample(field, col / (cells - 1), row / (cells - 1)).pm25)
              if (!colour) continue
              paint.fillStyle = colour
              paint.fillRect(col, row, 1, 1)
            }
          }
          context.imageSmoothingEnabled = true
          // Multiply keeps the coastline and the city visible under the colour.
          context.globalCompositeOperation = picture ? 'multiply' : 'source-over'
          context.drawImage(small, 0, 0, size, size)
          context.globalCompositeOperation = 'lighter'
          context.globalAlpha = 0.35
          context.drawImage(small, 0, 0, size, size)
          context.globalAlpha = 1
          context.globalCompositeOperation = 'source-over'
        }
      } else if (layer === 'aerosol' && aerosol) {
        const image = await loadImage(aerosol.image).catch(() => null)
        if (!alive) return
        if (image) {
          context.globalAlpha = 0.85
          context.drawImage(image, 0, 0, size, size)
          context.globalAlpha = 1
        }
      }
      const spot = home ? homePosition(field.bbox, home.lat, home.lon) : null
      if (spot) {
        const x = spot.x * size
        const y = spot.y * size
        const glow = context.createRadialGradient(x, y, 0, x, y, 18)
        glow.addColorStop(0, 'rgba(255, 215, 154, 0.95)')
        glow.addColorStop(0.25, 'rgba(255, 154, 46, 0.7)')
        glow.addColorStop(1, 'rgba(255, 154, 46, 0)')
        context.fillStyle = glow
        context.beginPath()
        context.arc(x, y, 18, 0, Math.PI * 2)
        context.fill()
      }
    }
    void draw()
    const observer = new ResizeObserver(() => { void draw() })
    observer.observe(holder)
    return () => { alive = false; observer.disconnect() }
  }, [field, picture, aerosol, layer, home])

  // The moving layer: particles carried by the wind, leaving fading trails.
  useEffect(() => {
    const canvas = trails.current
    const holder = wrap.current
    if (!canvas || !holder || !field) return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let particles: Particle[] = Array.from({ length: COUNT }, () => ({ x: Math.random(), y: Math.random(), age: Math.floor(Math.random() * 90) }))
    let frame = 0
    const context = canvas.getContext('2d')
    if (!context) return
    const size = () => {
      const width = Math.round(holder.getBoundingClientRect().width)
      canvas.width = width
      canvas.height = width
    }
    size()
    const observer = new ResizeObserver(size)
    observer.observe(holder)

    const draw = () => {
      const width = canvas.width
      // Fade what is already there, so each particle leaves a short tail.
      context.globalCompositeOperation = 'destination-in'
      context.fillStyle = 'rgba(0, 0, 0, 0.9)'
      context.fillRect(0, 0, width, width)
      context.globalCompositeOperation = 'lighter'
      context.strokeStyle = 'rgba(255, 228, 190, 0.55)'
      context.lineWidth = 1
      context.beginPath()
      particles = particles.map((particle) => {
        const next = step(particle, field, 1)
        if (next.age > 0) {
          context.moveTo(particle.x * width, particle.y * width)
          context.lineTo(next.x * width, next.y * width)
        }
        return next
      })
      context.stroke()
      frame = document.hidden ? 0 : requestAnimationFrame(draw)
    }
    const wake = () => { if (!document.hidden && !frame && !reduced) frame = requestAnimationFrame(draw) }
    if (reduced) {
      for (let index = 0; index < 30; index += 1) draw()
      cancelAnimationFrame(frame)
      frame = 0
    } else {
      wake()
    }
    document.addEventListener('visibilitychange', wake)
    return () => {
      cancelAnimationFrame(frame)
      document.removeEventListener('visibilitychange', wake)
      observer.disconnect()
    }
  }, [field])

  return (
    <figure className="air-map">
      <div ref={wrap} className="air-map-canvas" role="img" aria-label="Map of the region around home with air quality and wind">
        <canvas ref={ground} />
        <canvas ref={trails} />
        {!field && <p className="empty">{problem || 'Loading the map.'}</p>}
      </div>
      <figcaption>
        <span className="air-map-layers" role="group" aria-label="Map layer">
          <button aria-pressed={layer === 'air'} onClick={() => setLayer('air')}>Air quality model</button>
          <button aria-pressed={layer === 'aerosol'} onClick={() => setLayer('aerosol')} disabled={!aerosol}>Satellite aerosol</button>
          <button aria-pressed={layer === 'none'} onClick={() => setLayer('none')}>Picture only</button>
        </span>
        <span className="air-map-credit">
          {picture ? 'Picture from ' + picture.source + ', ' + picture.date + ', NASA GIBS. ' : ''}
          Wind and air from Open-Meteo and Copernicus CAMS.
        </span>
      </figcaption>
    </figure>
  )
}
