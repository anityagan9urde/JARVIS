// Push to talk: record while held, transcribe locally, discard the recording.

import { api } from './api'

const MAX_MS = 30000
/** Shorter than this is a tap, not speech: nothing worth sending. */
export const MIN_MS = 400
export const TAP_HINT = 'Hold the microphone button while you speak.'

export type Recording = { stop: () => Promise<string> }

/** Start recording. Call stop() to end it and get the transcribed words. */
export async function record(): Promise<Recording> {
  if (typeof MediaRecorder === 'undefined' || !MediaRecorder.isTypeSupported('audio/webm')) {
    throw new Error('This microphone format is unavailable.')
  }
  await window.jarvis?.grantMedia('audio')
  const microphone = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
  const chunks: BlobPart[] = []
  const recorder = new MediaRecorder(microphone, { mimeType: 'audio/webm' })
  recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data) }

  const finished = new Promise<void>((resolve) => { recorder.onstop = () => resolve() })
  recorder.start()
  const started = performance.now()
  const limit = window.setTimeout(() => { if (recorder.state === 'recording') recorder.stop() }, MAX_MS)

  return {
    async stop() {
      window.clearTimeout(limit)
      if (recorder.state === 'recording') recorder.stop()
      await finished
      microphone.getTracks().forEach((track) => track.stop())
      if (performance.now() - started < MIN_MS) throw new Error(TAP_HINT)
      if (!chunks.length) return ''
      const blob = new Blob(chunks, { type: 'audio/webm' })
      const data = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result))
        reader.onerror = () => reject(new Error('The recording could not be read.'))
        reader.readAsDataURL(blob)
      })
      return (await api.transcribe(data)).text.trim()
    },
  }
}
