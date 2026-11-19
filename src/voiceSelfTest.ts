// A muted self-test of the voice path, used only by scripts/e2e-voice.mjs.
// It plays at zero volume, so nothing is heard.

import { isSpeaking, listOutputs, onLevel, setOutput, setVolume, speak, stopSpeaking } from './voice'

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

    // Barge-in: start a long reply, cut it off once audio is flowing, and time how fast it goes quiet.
    let level = 0
    const watch = onLevel((value) => { level = value })
    const long = speak('This is a long answer. It has several sentences. Each one takes a moment to say. You should never have to hear all of them. The owner can stop me at any time.', { whole: true })
    const deadline = performance.now() + 20000
    while (level === 0 && performance.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 20))
    report.bargeHeardAudio = level > 0
    const cutAt = performance.now()
    stopSpeaking()
    await long
    report.bargeStopMs = Math.round(performance.now() - cutAt)
    report.bargeStillSpeaking = isSpeaking()
    watch()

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
