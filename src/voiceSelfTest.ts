// A muted self-test of the voice path, used only by scripts/e2e-voice.mjs.
// It plays at zero volume, so nothing is heard.

import { listOutputs, onLevel, setOutput, setVolume, speak } from './voice'

export async function voiceSelfTest() {
  const report: Record<string, unknown> = {}
  try {
    const outputs = await listOutputs()
    report.outputs = outputs.length
    report.named = outputs.filter((device) => device.label && device.label !== 'Unnamed output').length
    report.labels = outputs.map((device) => device.label)

    setVolume(0)
    let peak = 0
    const stop = onLevel((level) => { peak = Math.max(peak, level) })
    const started = performance.now()
    await speak('Systems online. All checks complete.')
    report.speakSeconds = Math.round(performance.now() - started) / 1000
    stop()
    report.peakLevel = Math.round(peak * 1000) / 1000

    const other = outputs.find((device) => device.deviceId !== 'default' && device.deviceId !== 'communications')
    if (other) {
      try {
        report.switchedTo = await setOutput(other.deviceId)
      } catch (cause) {
        report.switchError = String(cause)
      }
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((track) => track.stop())
      report.microphoneOpenedWithoutGrant = true
    } catch {
      report.microphoneOpenedWithoutGrant = false
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      stream.getTracks().forEach((track) => track.stop())
      report.cameraOpenedWithoutGrant = true
    } catch {
      report.cameraOpenedWithoutGrant = false
    }
  } catch (cause) {
    report.error = String(cause)
  }
  return report
}
