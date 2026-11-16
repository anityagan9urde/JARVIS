// Draws the orb with WebGL2: glowing nodes and filaments, additive light on a transparent canvas.
// No library. The whole scene is two draw calls.

import { build } from './geometry'
import type { Mood } from '../presence'

type Reading = { mood: Mood; level: number }
type Look = { pace: number; scale: number; lines: number; warm: [number, number, number]; bright: [number, number, number] }

const EMBER: [number, number, number] = [1.0, 0.6, 0.18]
const FILAMENT: [number, number, number] = [1.0, 0.84, 0.6]
const TIDE: [number, number, number] = [0.56, 0.76, 0.88]
const FLARE: [number, number, number] = [1.0, 0.29, 0.23]

const LOOKS: Record<Mood, Look> = {
  idle: { pace: 0.55, scale: 1.0, lines: 0.5, warm: EMBER, bright: FILAMENT },
  listening: { pace: 0.9, scale: 0.94, lines: 0.75, warm: [0.78, 0.7, 0.55], bright: TIDE },
  thinking: { pace: 2.3, scale: 1.0, lines: 1.25, warm: EMBER, bright: FILAMENT },
  speaking: { pace: 1.15, scale: 1.02, lines: 0.9, warm: EMBER, bright: FILAMENT },
  alert: { pace: 3.2, scale: 1.05, lines: 1.3, warm: FLARE, bright: [1.0, 0.7, 0.6] },
}

/** The resting orb fills this share of its canvas. The rest is headroom for speech. */
const FIT = 0.7

const VERTEX = `#version 300 es
in vec3 position;
in float shell;
in float phase;
uniform mat4 uView;
uniform float uTime;
uniform float uLevel;
uniform float uScale;
uniform float uPoint;
uniform float uStill;
out float vDepth;
out float vPulse;
void main() {
  vec3 p = position;
  float breathe = sin(uTime * (0.6 + phase) + phase * 6.2832);
  p *= 1.0 + breathe * (0.012 + uLevel * 0.06) * (1.0 - uStill);
  float turn = uTime * 0.11 * (shell < 0.5 ? 1.0 : (shell < 1.5 ? -1.5 : 2.4));
  float c = cos(turn);
  float s = sin(turn);
  p.xz = mat2(c, -s, s, c) * p.xz;
  p *= uScale;
  vec4 clip = uView * vec4(p, 1.0);
  gl_Position = clip;
  vDepth = clip.w;
  vPulse = 0.5 + 0.5 * sin(uTime * 1.7 + phase * 40.0);
  gl_PointSize = uPoint * (1.0 + (2.0 - shell) * 0.3) * (0.65 + 0.7 * fract(phase * 7.0)) / clip.w;
}`

const FRAGMENT = `#version 300 es
precision highp float;
uniform vec3 uWarm;
uniform vec3 uBright;
uniform float uLines;
uniform float uIsPoint;
uniform float uLevel;
in float vDepth;
in float vPulse;
out vec4 colour;
void main() {
  float near = clamp(4.3 - vDepth, 0.0, 1.6) / 1.6;
  float depth = 0.12 + 0.88 * near * near;
  float alpha;
  if (uIsPoint > 0.5) {
    vec2 q = abs(gl_PointCoord - 0.5);
    // Nodes are small soft squares, like lit components, not round stars.
    float square = 1.0 - smoothstep(0.26, 0.5, max(q.x, q.y));
    alpha = square * (0.45 + 0.55 * vPulse) * depth;
  } else {
    alpha = (0.07 + 0.2 * vPulse * vPulse) * uLines * depth;
  }
  alpha *= 0.85 + uLevel * 0.7;
  vec3 tint = mix(uWarm, uBright, vPulse * (0.35 + 0.5 * uLevel));
  colour = vec4(tint * alpha, alpha);
}`

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)
  if (!shader) throw new Error('shader')
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) || 'shader')
  return shader
}

function view(aspect: number): Float32Array {
  // A camera three units back, looking at the centre, tilted a little to show depth.
  const focal = 1 / Math.tan((38 * Math.PI) / 360)
  const tilt = 0.32
  const c = Math.cos(tilt)
  const s = Math.sin(tilt)
  const near = 0.5
  const far = 10
  const range = 1 / (near - far)
  return new Float32Array([
    focal / aspect, 0, 0, 0,
    0, focal * c, s * (far + near) * range, -s,
    0, -focal * s, c * (far + near) * range, -c,
    0, 0, -3.4 * (far + near) * range + 2 * far * near * range, 3.4,
  ])
}

function mix(from: number, to: number, amount: number): number {
  return from + (to - from) * amount
}

export function start(canvas: HTMLCanvasElement, read: () => Reading): { stop: () => void; ok: boolean } {
  const found = canvas.getContext('webgl2', { alpha: true, antialias: true, premultipliedAlpha: true, powerPreference: 'low-power' })
  if (!found) return { stop: () => undefined, ok: false }
  const gl: WebGL2RenderingContext = found

  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const orb = build(1987)
  let program: WebGLProgram
  let uniforms: Record<string, WebGLUniformLocation | null> = {}
  let nodeCount = 0

  function setup(context: WebGL2RenderingContext) {
    program = context.createProgram() as WebGLProgram
    context.attachShader(program, compile(context, context.VERTEX_SHADER, VERTEX))
    context.attachShader(program, compile(context, context.FRAGMENT_SHADER, FRAGMENT))
    context.linkProgram(program)
    if (!context.getProgramParameter(program, context.LINK_STATUS)) throw new Error(context.getProgramInfoLog(program) || 'link')
    context.useProgram(program)
    const attribute = (name: string, data: Float32Array, size: number) => {
      const buffer = context.createBuffer()
      context.bindBuffer(context.ARRAY_BUFFER, buffer)
      context.bufferData(context.ARRAY_BUFFER, data, context.STATIC_DRAW)
      const location = context.getAttribLocation(program, name)
      context.enableVertexAttribArray(location)
      context.vertexAttribPointer(location, size, context.FLOAT, false, 0, 0)
    }
    context.bindVertexArray(context.createVertexArray())
    attribute('position', orb.positions, 3)
    attribute('shell', orb.shell, 1)
    attribute('phase', orb.phase, 1)
    context.bindBuffer(context.ELEMENT_ARRAY_BUFFER, context.createBuffer())
    context.bufferData(context.ELEMENT_ARRAY_BUFFER, orb.edges, context.STATIC_DRAW)
    nodeCount = orb.positions.length / 3
    uniforms = {}
    for (const name of ['uView', 'uTime', 'uLevel', 'uScale', 'uPoint', 'uStill', 'uWarm', 'uBright', 'uLines', 'uIsPoint']) {
      uniforms[name] = context.getUniformLocation(program, name)
    }
    context.disable(context.DEPTH_TEST)
    context.enable(context.BLEND)
    context.blendFunc(context.ONE, context.ONE)
    context.clearColor(0, 0, 0, 0)
  }

  try {
    setup(gl)
  } catch (cause) {
    console.warn('The orb could not start WebGL and is using its plain glow instead.', cause)
    return { stop: () => undefined, ok: false }
  }

  // Everything eases toward its target, so a change of mood is a glide and not a cut.
  const now = { pace: 0.55, scale: 1, lines: 0.5, level: 0, warm: [...EMBER], bright: [...FILAMENT] }
  let clock = 0
  let last = performance.now()
  let frame = 0
  let skipped = 0
  let running = true
  let lost = false

  function draw(time: number) {
    frame = 0
    if (!running || lost) return
    const reading = read()
    const calm = reading.mood === 'idle' && reading.level < 0.01
    // Idle and unfocused: a third of the frames is plenty, and it leaves the GPU alone.
    if (calm && !document.hasFocus() && (skipped = (skipped + 1) % 3) !== 0) {
      frame = requestAnimationFrame(draw)
      return
    }
    const elapsed = Math.min(0.1, (time - last) / 1000)
    last = time
    const look = LOOKS[reading.mood] ?? LOOKS.idle
    const ease = 1 - Math.exp(-elapsed * 5)
    const quick = 1 - Math.exp(-elapsed * 18)
    now.pace = mix(now.pace, reduced ? 0.12 : look.pace, ease)
    now.lines = mix(now.lines, look.lines, ease)
    now.level = mix(now.level, reading.level, quick)
    now.scale = mix(now.scale, look.scale + now.level * 0.24, quick)
    for (let channel = 0; channel < 3; channel += 1) {
      now.warm[channel] = mix(now.warm[channel], look.warm[channel], ease)
      now.bright[channel] = mix(now.bright[channel], look.bright[channel], ease)
    }
    clock += elapsed * now.pace

    const width = canvas.width
    const height = canvas.height
    gl.viewport(0, 0, width, height)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.uniformMatrix4fv(uniforms.uView, false, view(width / Math.max(1, height)))
    gl.uniform1f(uniforms.uTime, clock)
    gl.uniform1f(uniforms.uLevel, now.level)
    gl.uniform1f(uniforms.uScale, now.scale * FIT)
    gl.uniform1f(uniforms.uPoint, Math.max(3, height * 0.028))
    gl.uniform1f(uniforms.uStill, reduced ? 1 : 0)
    gl.uniform3fv(uniforms.uWarm, now.warm)
    gl.uniform3fv(uniforms.uBright, now.bright)
    gl.uniform1f(uniforms.uLines, now.lines)
    gl.uniform1f(uniforms.uIsPoint, 0)
    gl.drawElements(gl.LINES, orb.edges.length, gl.UNSIGNED_SHORT, 0)
    gl.uniform1f(uniforms.uIsPoint, 1)
    gl.drawArrays(gl.POINTS, 0, nodeCount)
    frame = requestAnimationFrame(draw)
  }

  function wake() {
    if (running && !lost && !document.hidden && !frame) {
      last = performance.now()
      frame = requestAnimationFrame(draw)
    }
  }
  function onVisibility() {
    if (document.hidden && frame) {
      cancelAnimationFrame(frame)
      frame = 0
    } else {
      wake()
    }
  }
  function onLost(event: Event) {
    event.preventDefault()
    lost = true
    if (frame) cancelAnimationFrame(frame)
    frame = 0
  }
  function onRestored() {
    try {
      setup(gl)
      lost = false
      wake()
    } catch {
      lost = true
    }
  }

  document.addEventListener('visibilitychange', onVisibility)
  canvas.addEventListener('webglcontextlost', onLost)
  canvas.addEventListener('webglcontextrestored', onRestored)
  wake()

  return {
    ok: true,
    stop() {
      running = false
      if (frame) cancelAnimationFrame(frame)
      document.removeEventListener('visibilitychange', onVisibility)
      canvas.removeEventListener('webglcontextlost', onLost)
      canvas.removeEventListener('webglcontextrestored', onRestored)
    },
  }
}
