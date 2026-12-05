import assert from 'node:assert/strict'
import { test } from 'node:test'

import { matchOutput } from '../src/outputMatch.ts'

const devices = [
  { deviceId: 'default', label: 'Default - Speakers (Realtek High Definition Audio)' },
  { deviceId: 'communications', label: 'Communications - Headset (USB Audio Device)' },
  { deviceId: 'id-realtek', label: 'Speakers (Realtek High Definition Audio)' },
  { deviceId: 'id-usb', label: 'Headset (USB Audio Device)' },
  { deviceId: 'id-nvidia', label: 'LG ULTRAGEAR (NVIDIA High Definition Audio)' },
  { deviceId: 'id-fx', label: 'FxSound Speakers (FxSound Audio Enhancer)' },
]

test('matches by device id and by exact label', () => {
  assert.equal(matchOutput(devices, 'id-usb')?.deviceId, 'id-usb')
  assert.equal(matchOutput(devices, 'headset (usb audio device)')?.deviceId, 'id-usb')
})

test('matches spoken names', () => {
  assert.equal(matchOutput(devices, 'USB')?.deviceId, 'id-usb')
  assert.equal(matchOutput(devices, 'the usb headset')?.deviceId, 'id-usb')
  assert.equal(matchOutput(devices, 'headphones')?.deviceId, 'id-usb')
  assert.equal(matchOutput(devices, 'Realtek speakers')?.deviceId, 'id-realtek')
  assert.equal(matchOutput(devices, 'the monitor')?.deviceId, 'id-nvidia')
  assert.equal(matchOutput(devices, 'fxsound')?.deviceId, 'id-fx')
  assert.equal(matchOutput(devices, 'LG')?.deviceId, 'id-nvidia')
})

test('default means the system default', () => {
  assert.equal(matchOutput(devices, 'default')?.deviceId, 'default')
  assert.equal(matchOutput(devices, 'System Default')?.deviceId, 'default')
})

test('returns nothing when unsure', () => {
  assert.equal(matchOutput(devices, 'speakers'), null) // Realtek and FxSound both match
  assert.equal(matchOutput(devices, 'bluetooth earbuds'), null)
  assert.equal(matchOutput(devices, ''), null)
  assert.equal(matchOutput(devices, 'the'), null)
  assert.equal(matchOutput([], 'usb'), null)
})

test('a newly connected headset takes over, in stereo rather than hands-free', async () => {
  const { newHeadset } = await import('../src/outputMatch.ts')
  const before = [{ deviceId: 'default', label: 'Default - Speakers (Realtek(R) Audio)' }, { deviceId: 'spk', label: 'Speakers (Realtek(R) Audio)' }]
  const after = [...before,
    { deviceId: 'hf', label: 'Headset (Rockerz 255 Pro+ Hands-Free)' },
    { deviceId: 'st', label: 'Headphones (Rockerz 255 Pro+)' }]
  assert.equal(newHeadset(before, after)?.deviceId, 'st')
  assert.equal(newHeadset(after, after), null)
  assert.equal(newHeadset(before, [...before, { deviceId: 'mon', label: 'MSI MP271 (NVIDIA High Definition Audio)' }]), null)
  assert.equal(newHeadset(before, [...before, { deviceId: 'hf', label: 'Headset (Rockerz 255 Pro+ Hands-Free)' }])?.deviceId, 'hf')
})
