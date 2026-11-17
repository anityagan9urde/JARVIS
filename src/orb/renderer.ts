// Draws the gyroscope orb with WebGL2: rings as light added to light, then two glows,
// one tight and one wide, composed on a transparent canvas. No library.

import type { Mood } from '../presence'
import { MAX_LAYERS, STRIDE, build, type Layer } from './geometry'

type Reading = { mood: Mood; level: number }
type Rgb = [number, number, number]
type Look = { pace: number; flicker: number; scan: number; tint: Rgb; hot: Rgb; bloom: number; tip: number }

const LOOKS: Record<Mood, Look> = {
  idle: { pace: 0.6, flicker: 0.35, scan: 0.25, tint: [1.0, 0.6, 0.17], hot: [1.0, 0.9, 0.7], bloom: 1.0, tip: 0 },
  listening: { pace: 0.85, flicker: 0.4, scan: 0.5, tint: [0.62, 0.78, 0.92], hot: [0.9, 0.97, 1.0], bloom: 1.05, tip: 0 },
  thinking: { pace: 2.4, flicker: 1.0, scan: 1.6, tint: [1.0, 0.6, 0.17], hot: [1.0, 0.92, 0.75], bloom: 1.25, tip: 0.08 },
  speaking: { pace: 1.1, flicker: 0.55, scan: 0.8, tint: [1.0, 0.62, 0.18], hot: [1.0, 0.93, 0.78], bloom: 1.2, tip: 0 },
  alert: { pace: 3.0, flicker: 1.2, scan: 2.2, tint: [1.0, 0.24, 0.16], hot: [1.0, 0.75, 0.62], bloom: 1.45, tip: 0.12 },
}

/** How far back the camera sits. Leaves room for the rim streaks and the swell of speech. */
const CAMERA_DISTANCE = 4.4

const SCENE_VS = `#version 300 es
in vec3 position;
in float layer;
in float bright;
in float phase;
in float along;
in float tip;
uniform mat4 uView;
uniform mat3 uRot[${MAX_LAYERS}];
uniform vec3 uOff[${MAX_LAYERS}];
uniform float uPush[${MAX_LAYERS}];
uniform float uLevel;
uniform float uTipBase;
uniform float uPointScale;
uniform float uIsPoint;
uniform float uTime;
uniform float uFlicker;
uniform float uScan;
out float vBright;
out float vDepth;
void main() {
  int i = int(layer + 0.5);
  vec3 p = position;
  p *= 1.0 + uPush[i] * uLevel;
  p *= 1.0 + tip * (uTipBase + uLevel * 0.55);
  p = uRot[i] * p + uOff[i];
  vec4 clip = uView * vec4(p, 1.0);
  gl_Position = clip;
  vDepth = clip.w;
  float shimmer = 0.6 + 0.4 * sin(uTime * (1.5 + phase * 4.0) * uFlicker + phase * 61.0);
  float scan = pow(0.5 + 0.5 * sin((along * 3.0 - uTime * uScan + phase * 7.0) * 6.2832), 10.0);
  vBright = bright * shimmer + scan * bright * 0.9;
  if (uIsPoint > 0.5) gl_PointSize = uPointScale * along / clip.w;
}`

const SCENE_FS = `#version 300 es
precision highp float;
uniform vec3 uTint;
uniform vec3 uHot;
uniform float uIsPoint;
uniform float uNear;
in float vBright;
in float vDepth;
out vec4 colour;
void main() {
  float depth = clamp((uNear + 1.1 - vDepth) / 1.8, 0.22, 1.0);
  float alpha = vBright * depth;
  if (uIsPoint > 0.5) alpha *= smoothstep(0.5, 0.15, length(gl_PointCoord - 0.5));
  else alpha *= 0.85;
  vec3 c = mix(uTint, uHot, clamp(vBright - 0.55, 0.0, 1.0));
  colour = vec4(c * alpha, alpha);
}`

const QUAD_VS = `#version 300 es
in vec2 corner;
out vec2 vUv;
void main() { vUv = corner * 0.5 + 0.5; gl_Position = vec4(corner, 0.0, 1.0); }`

const BLUR_FS = `#version 300 es
precision highp float;
uniform sampler2D uImage;
uniform vec2 uStep;
in vec2 vUv;
out vec4 colour;
void main() {
  vec4 sum = texture(uImage, vUv) * 0.2270270;
  sum += (texture(uImage, vUv + uStep * 1.3846) + texture(uImage, vUv - uStep * 1.3846)) * 0.3162162;
  sum += (texture(uImage, vUv + uStep * 3.2308) + texture(uImage, vUv - uStep * 3.2308)) * 0.0702703;
  colour = sum;
}`

const COMPOSE_FS = `#version 300 es
precision highp float;
uniform sampler2D uScene;
uniform sampler2D uGlow;
uniform sampler2D uWide;
uniform float uBloom;
in vec2 vUv;
out vec4 colour;
void main() {
  vec3 c = texture(uScene, vUv).rgb + texture(uGlow, vUv).rgb * 1.5 * uBloom + texture(uWide, vUv).rgb * 1.2 * uBloom;
  c = 1.0 - exp(-c * 1.35);
  colour = vec4(c, clamp(max(c.r, max(c.g, c.b)), 0.0, 1.0));
}`

// ---------------------------------------------------------------- maths

function rotation(axis: [number, number, number], angle: number): number[] {
  const [x, y, z] = axis
  const c = Math.cos(angle)
  const s = Math.sin(angle)
  const t = 1 - c
  return [t * x * x + c, t * x * y + s * z, t * x * z - s * y,
    t * x * y - s * z, t * y * y + c, t * y * z + s * x,
    t * x * z + s * y, t * y * z - s * x, t * z * z + c]
}

function multiply3(a: number[], b: number[]): number[] {
  const out = new Array<number>(9)
  for (let col = 0; col < 3; col += 1)
    for (let row = 0; row < 3; row += 1)
      out[col * 3 + row] = a[row] * b[col * 3] + a[3 + row] * b[col * 3 + 1] + a[6 + row] * b[col * 3 + 2]
  return out
}

/** Perspective projection with the camera pulled back along z. */
function viewMatrix(): Float32Array {
  const f = 1 / Math.tan(0.31)
  const near = 0.5
  const far = 12
  const r = 1 / (near - far)
  const projection = [f, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * r, -1, 0, 0, 2 * far * near * r, 0]
  const move = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, -CAMERA_DISTANCE, 1]
  const out = new Array<number>(16).fill(0)
  for (let c = 0; c < 4; c += 1)
    for (let row = 0; row < 4; row += 1)
      for (let k = 0; k < 4; k += 1) out[c * 4 + row] += projection[k * 4 + row] * move[c * 4 + k]
  return new Float32Array(out)
}

// ---------------------------------------------------------------- WebGL plumbing

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)
  if (!shader) throw new Error('shader')
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) || 'shader')
  return shader
}

function link(gl: WebGL2RenderingContext, vertex: string, fragment: string): WebGLProgram {
  const program = gl.createProgram()
  if (!program) throw new Error('program')
  gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, vertex))
  gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, fragment))
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || 'link')
  return program
}

type Target = { texture: WebGLTexture; framebuffer: WebGLFramebuffer; width: number; height: number }

function makeTarget(gl: WebGL2RenderingContext, width: number, height: number, floats: boolean): Target {
  const texture = gl.createTexture() as WebGLTexture
  gl.bindTexture(gl.TEXTURE_2D, texture)
  if (floats) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, width, height, 0, gl.RGBA, gl.HALF_FLOAT, null)
  else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, width, height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
  const framebuffer = gl.createFramebuffer() as WebGLFramebuffer
  gl.bindFramebuffer(gl.FRAMEBUFFER, framebuffer)
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0)
  return { texture, framebuffer, width, height }
}

function mix(from: number, to: number, amount: number): number {
  return from + (to - from) * amount
}

// ---------------------------------------------------------------- the orb

export function start(canvas: HTMLCanvasElement, read: () => Reading): { stop: () => void; ok: boolean } {
  const found = canvas.getContext('webgl2', { alpha: true, antialias: true, premultipliedAlpha: true, powerPreference: 'low-power' })
  if (!found) return { stop: () => undefined, ok: false }
  const gl: WebGL2RenderingContext = found
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const orb = build(11)
  const layers: Layer[] = orb.layers
  const view = viewMatrix()
  const offsets = new Float32Array(MAX_LAYERS * 3)
  const pushes = new Float32Array(MAX_LAYERS)
  layers.forEach((layer, index) => { offsets.set(layer.offset, index * 3); pushes[index] = layer.push })
  const tilt = multiply3(rotation([1, 0, 0], 0.32), rotation([0, 0, 1], -0.12))

  type Gpu = {
    scene: WebGLProgram; blur: WebGLProgram; compose: WebGLProgram
    lines: { array: WebGLVertexArrayObject; count: number }; points: { array: WebGLVertexArrayObject; count: number }
    quad: WebGLVertexArrayObject; floats: boolean
    uniforms: Record<string, WebGLUniformLocation | null>
    targets: { size: number; scene: Target; a: Target; b: Target; c: Target; d: Target } | null
  }
  let gpu: Gpu

  function setup(): Gpu {
    const scene = link(gl, SCENE_VS, SCENE_FS)
    const blur = link(gl, QUAD_VS, BLUR_FS)
    const compose = link(gl, QUAD_VS, COMPOSE_FS)
    const fields: [string, number][] = [['position', 3], ['layer', 1], ['bright', 1], ['phase', 1], ['along', 1], ['tip', 1]]
    const vertexArray = (data: Float32Array) => {
      const array = gl.createVertexArray() as WebGLVertexArrayObject
      gl.bindVertexArray(array)
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW)
      let offset = 0
      for (const [name, size] of fields) {
        const location = gl.getAttribLocation(scene, name)
        if (location >= 0) {
          gl.enableVertexAttribArray(location)
          gl.vertexAttribPointer(location, size, gl.FLOAT, false, STRIDE * 4, offset)
        }
        offset += size * 4
      }
      return { array, count: data.length / STRIDE }
    }
    const lines = vertexArray(orb.lines)
    const points = vertexArray(orb.points)
    const quad = gl.createVertexArray() as WebGLVertexArrayObject
    gl.bindVertexArray(quad)
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW)
    for (const program of [blur, compose]) {
      const location = gl.getAttribLocation(program, 'corner')
      gl.enableVertexAttribArray(location)
      gl.vertexAttribPointer(location, 2, gl.FLOAT, false, 0, 0)
    }
    const uniforms: Record<string, WebGLUniformLocation | null> = {}
    for (const name of ['uView', 'uLevel', 'uTipBase', 'uPointScale', 'uIsPoint', 'uTime', 'uFlicker', 'uScan', 'uTint', 'uHot', 'uNear']) uniforms[name] = gl.getUniformLocation(scene, name)
    uniforms.uRot = gl.getUniformLocation(scene, 'uRot[0]')
    uniforms.uOff = gl.getUniformLocation(scene, 'uOff[0]')
    uniforms.uPush = gl.getUniformLocation(scene, 'uPush[0]')
    uniforms.uImage = gl.getUniformLocation(blur, 'uImage')
    uniforms.uStep = gl.getUniformLocation(blur, 'uStep')
    uniforms.uScene = gl.getUniformLocation(compose, 'uScene')
    uniforms.uGlow = gl.getUniformLocation(compose, 'uGlow')
    uniforms.uWide = gl.getUniformLocation(compose, 'uWide')
    uniforms.uBloom = gl.getUniformLocation(compose, 'uBloom')
    return { scene, blur, compose, lines, points, quad, floats: Boolean(gl.getExtension('EXT_color_buffer_float')), uniforms, targets: null }
  }

  function targets() {
    const size = Math.max(64, Math.min(canvas.width, canvas.height))
    if (gpu.targets && gpu.targets.size === size) return gpu.targets
    const half = Math.max(32, size >> 1)
    const quarter = Math.max(16, size >> 2)
    gpu.targets = {
      size,
      scene: makeTarget(gl, size, size, gpu.floats),
      a: makeTarget(gl, half, half, gpu.floats), b: makeTarget(gl, half, half, gpu.floats),
      c: makeTarget(gl, quarter, quarter, gpu.floats), d: makeTarget(gl, quarter, quarter, gpu.floats),
    }
    return gpu.targets
  }

  function blurInto(from: Target, temp: Target, into: Target, spread: number) {
    gl.useProgram(gpu.blur)
    gl.bindVertexArray(gpu.quad)
    gl.activeTexture(gl.TEXTURE0)
    gl.uniform1i(gpu.uniforms.uImage, 0)
    const passes: [Target, Target, [number, number]][] = [[from, temp, [spread / temp.width, 0]], [temp, into, [0, spread / into.height]]]
    for (const [source, destination, step] of passes) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, destination.framebuffer)
      gl.viewport(0, 0, destination.width, destination.height)
      gl.bindTexture(gl.TEXTURE_2D, source.texture)
      gl.uniform2fv(gpu.uniforms.uStep, step)
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    }
  }

  try {
    gpu = setup()
  } catch (cause) {
    console.warn('The orb could not start WebGL and is using its plain glow instead.', cause)
    return { stop: () => undefined, ok: false }
  }

  // Everything eases toward its target, so a change of mood is a glide and not a cut.
  const idle = LOOKS.idle
  const now = { ...idle, tint: [...idle.tint] as Rgb, hot: [...idle.hot] as Rgb, level: 0, clock: 0 }
  const rotations = new Float32Array(MAX_LAYERS * 9)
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
    const ease = 1 - Math.exp(-elapsed * 4)
    const quick = 1 - Math.exp(-elapsed * 16)
    now.pace = mix(now.pace, reduced ? 0.15 : look.pace, ease)
    now.flicker = mix(now.flicker, reduced ? 0.1 : look.flicker, ease)
    now.scan = mix(now.scan, reduced ? 0 : look.scan, ease)
    now.bloom = mix(now.bloom, look.bloom, ease)
    now.tip = mix(now.tip, look.tip, ease)
    for (let channel = 0; channel < 3; channel += 1) {
      now.tint[channel] = mix(now.tint[channel], look.tint[channel], ease)
      now.hot[channel] = mix(now.hot[channel], look.hot[channel], ease)
    }
    now.level = mix(now.level, Math.max(0, Math.min(1, reading.level)), quick)
    now.clock += elapsed * (now.pace + now.level * 1.4)

    const drift = rotation([0, 1, 0], now.clock * 0.07)
    layers.forEach((layer, index) => {
      rotations.set(multiply3(tilt, multiply3(drift, rotation(layer.axis, layer.start + now.clock * layer.speed))), index * 9)
    })

    const size = targets()
    const u = gpu.uniforms

    // 1. The rings, light added to light.
    gl.bindFramebuffer(gl.FRAMEBUFFER, size.scene.framebuffer)
    gl.viewport(0, 0, size.scene.width, size.scene.height)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE)
    gl.useProgram(gpu.scene)
    gl.uniformMatrix4fv(u.uView, false, view)
    gl.uniformMatrix3fv(u.uRot, false, rotations)
    gl.uniform3fv(u.uOff, offsets)
    gl.uniform1fv(u.uPush, pushes)
    gl.uniform1f(u.uLevel, now.level)
    gl.uniform1f(u.uTipBase, now.tip)
    gl.uniform1f(u.uTime, now.clock)
    gl.uniform1f(u.uFlicker, now.flicker)
    gl.uniform1f(u.uScan, now.scan)
    gl.uniform3fv(u.uTint, now.tint)
    gl.uniform3fv(u.uHot, now.hot)
    gl.uniform1f(u.uNear, CAMERA_DISTANCE)
    gl.uniform1f(u.uPointScale, size.scene.width * 0.016)
    gl.uniform1f(u.uIsPoint, 0)
    gl.bindVertexArray(gpu.lines.array)
    gl.drawArrays(gl.LINES, 0, gpu.lines.count)
    gl.uniform1f(u.uIsPoint, 1)
    gl.bindVertexArray(gpu.points.array)
    gl.drawArrays(gl.POINTS, 0, gpu.points.count)
    gl.disable(gl.BLEND)

    // 2. Two glows: a tight one at half size, a wide one at quarter size.
    blurInto(size.scene, size.a, size.b, 1.6)
    blurInto(size.b, size.a, size.b, 2.4)
    blurInto(size.b, size.c, size.d, 2.0)
    blurInto(size.d, size.c, size.d, 3.0)

    // 3. Put it together on the canvas.
    gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    gl.viewport(0, 0, canvas.width, canvas.height)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.useProgram(gpu.compose)
    gl.bindVertexArray(gpu.quad)
    const textures = [size.scene.texture, size.b.texture, size.d.texture]
    const names = ['uScene', 'uGlow', 'uWide']
    textures.forEach((texture, unit) => {
      gl.activeTexture(gl.TEXTURE0 + unit)
      gl.bindTexture(gl.TEXTURE_2D, texture)
      gl.uniform1i(u[names[unit]], unit)
    })
    gl.uniform1f(u.uBloom, now.bloom * (1 + now.level * 0.5))
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
    gl.activeTexture(gl.TEXTURE0)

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
      gpu = setup()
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
