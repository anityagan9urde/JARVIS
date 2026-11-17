// The corner eye: JARVIS when its window is away. It draws the same presence state as the orb.
// It has no access to the worker. It only receives state and can ask to open the main window.

import { PALETTE, SIZE, frame, type EyeInput } from './model'

type Bridge = {
  onPresence: (listener: (value: { mood: EyeInput['mood']; level: number; attention: boolean }) => void) => void
  onLook: (listener: (value: { x: number; y: number }) => void) => void
  hover: (over: boolean) => void
  open: () => void
  menu: () => void
}

const bridge = (window as unknown as { eye?: Bridge }).eye
const canvas = document.getElementById('eye') as HTMLCanvasElement
const context = canvas.getContext('2d') as CanvasRenderingContext2D
const image = context.createImageData(SIZE, SIZE)
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches

const state = { mood: 'idle' as EyeInput['mood'], level: 0, attention: false, lookX: 0, lookY: 0, hovered: false }
let blinkAt = performance.now() + 2500
let blinkStart = 0
let lastActive = performance.now()
let lastDrawn = ''

bridge?.onPresence((value) => {
  state.mood = value.mood
  state.level = value.level
  state.attention = value.attention
  if (value.mood !== 'idle' || value.attention) lastActive = performance.now()
})
// Look targets arrive a few times a second; the eye eases toward them so it moves like an eye, not a pointer.
const target = { x: 0, y: 0 }
bridge?.onLook((value) => {
  target.x = value.x
  target.y = value.y
})

function draw() {
  const now = performance.now()
  const seconds = now / 1000

  // Blink now and then; more slowly when nothing is happening.
  let blink = 0
  if (!reduced) {
    if (!blinkStart && now >= blinkAt) blinkStart = now
    if (blinkStart) {
      const progress = (now - blinkStart) / 170
      blink = progress >= 1 ? 0 : Math.sin(progress * Math.PI)
      if (progress >= 1) {
        blinkStart = 0
        blinkAt = now + 2600 + Math.random() * 4200
      }
    }
  }

  state.lookX += (target.x - state.lookX) * 0.35
  state.lookY += (target.y - state.lookY) * 0.35
  let lookX = Math.round(state.lookX * 20) / 20
  let lookY = Math.round(state.lookY * 20) / 20
  if (state.mood === 'thinking' && !reduced) {
    // Thinking: the eye darts, as if reading.
    lookX = Math.sin(seconds * 3.1) * 0.75
    lookY = Math.sin(seconds * 1.7) * 0.25 - 0.2
  }
  const awake = state.mood !== 'idle' || state.attention || state.hovered
  const input: EyeInput = {
    mood: state.attention && state.mood === 'idle' ? 'alert' : state.mood,
    level: state.level,
    lookX, lookY, blink,
    sleepy: now - lastActive > 5 * 60 * 1000,
    time: reduced ? 0 : seconds,
  }

  const pixels = frame(input)
  const key = pixels.join('')
  if (key !== lastDrawn) {
    lastDrawn = key
    for (let index = 0; index < pixels.length; index += 1) {
      const colour = PALETTE[pixels[index]]
      image.data[index * 4] = colour[0]
      image.data[index * 4 + 1] = colour[1]
      image.data[index * 4 + 2] = colour[2]
      image.data[index * 4 + 3] = colour[3]
    }
    context.putImageData(image, 0, 0)
  }
  // When nothing needs the owner, the eye fades almost away.
  document.body.dataset.awake = awake ? 'yes' : 'no'
}

draw()
window.setInterval(draw, 80)

// The window ignores the mouse until the pointer is over the eye, so clicks elsewhere pass through.
document.addEventListener('mousemove', () => {
  if (!state.hovered) {
    state.hovered = true
    bridge?.hover(true)
  }
})
document.addEventListener('mouseleave', () => {
  state.hovered = false
  bridge?.hover(false)
})
canvas.addEventListener('click', () => bridge?.open())
canvas.addEventListener('contextmenu', (event) => {
  event.preventDefault()
  bridge?.menu()
})
