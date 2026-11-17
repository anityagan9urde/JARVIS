import { useEffect, useRef, useState } from 'react'

import { api } from '../api'

type Source = { id: string; name: string }

/** Show JARVIS one screen, window or camera frame, and ask about it. Nothing is kept. */
export function Observe() {
  const [sources, setSources] = useState<Source[]>([])
  const [sourceId, setSourceId] = useState('')
  const [image, setImage] = useState('')
  const [label, setLabel] = useState('')
  const [question, setQuestion] = useState('What is in this picture?')
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const camera = useRef<MediaStream | null>(null)

  useEffect(() => () => { camera.current?.getTracks().forEach((track) => track.stop()) }, [])

  async function listSources() {
    setError('')
    try {
      const found = await window.jarvis?.listCaptureSources()
      if (!found) throw new Error('Open JARVIS in the desktop app.')
      setSources(found)
      setSourceId(found[0]?.id || '')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    }
  }

  async function captureScreen() {
    if (!sourceId) return
    setError('')
    try {
      const data = await window.jarvis?.captureSource(sourceId)
      if (!data) throw new Error('That screen could not be captured.')
      setImage(data)
      setLabel(sources.find((source) => source.id === sourceId)?.name || 'Screen')
      setAnswer('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    }
  }

  async function captureCamera() {
    setError('')
    // When watching is on, the camera belongs to the perception process. Ask it for a frame.
    try {
      const shared = await api.perceptionFrame()
      setImage(shared.image)
      setLabel('Camera')
      setAnswer('')
      return
    } catch {
      // Watching is off: open the camera directly for one frame.
    }
    try {
      await window.jarvis?.grantMedia('video')
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      camera.current = stream
      const video = document.createElement('video')
      video.srcObject = stream
      video.muted = true
      await video.play()
      await new Promise((resolve) => window.setTimeout(resolve, 350))
      const canvas = document.createElement('canvas')
      canvas.width = Math.min(video.videoWidth || 1280, 1280)
      canvas.height = Math.round(canvas.width * ((video.videoHeight || 720) / (video.videoWidth || 1280)))
      canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
      setImage(canvas.toDataURL('image/jpeg', 0.86))
      setLabel('Camera')
      setAnswer('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The camera is unavailable.')
    } finally {
      camera.current?.getTracks().forEach((track) => track.stop())
      camera.current = null
    }
  }

  async function ask() {
    if (!image || !question.trim()) return
    setBusy(true)
    setError('')
    try {
      setAnswer((await api.vision(question.trim(), image)).reply)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="view">
      <h2>Show me something</h2>
      <p className="view-note">One capture at a time, only when you ask. It stays in memory and goes only to the model on this computer.</p>
      <p className="observe-actions">
        <button className="plain-action" onClick={() => void listSources()}>Choose a screen or window</button>
        <button className="plain-action" onClick={() => void captureCamera()}>Take one camera frame</button>
      </p>
      {sources.length > 0 && (
        <p className="observe-actions">
          <label className="sr-only" htmlFor="capture-source">Screen or window</label>
          <select id="capture-source" value={sourceId} onChange={(event) => setSourceId(event.target.value)}>{sources.map((source) => <option key={source.id} value={source.id}>{source.name}</option>)}</select>
          <button className="plain-action" onClick={() => void captureScreen()}>Capture it</button>
        </p>
      )}
      {image && (
        <>
          <img className="capture" src={image} alt={'Captured ' + label} />
          <form className="add-line" onSubmit={(event) => { event.preventDefault(); void ask() }}>
            <label className="sr-only" htmlFor="capture-question">Question about the capture</label>
            <input id="capture-question" value={question} onChange={(event) => setQuestion(event.target.value)} />
            <button type="submit" disabled={busy}>{busy ? 'Looking' : 'Ask'}</button>
            <button type="button" onClick={() => { setImage(''); setAnswer('') }}>Discard</button>
          </form>
        </>
      )}
      {answer && <p className="observe-answer">{answer}</p>}
      {error && <p className="problem" role="alert">{error}</p>}
    </div>
  )
}
