import { useEffect, useRef, useState } from 'react'
import { Camera, Eye, Mic, Monitor, Play, Square, Volume2, X } from 'lucide-react'
import { api } from './api'

type MediaKind = 'mic' | 'camera' | 'screen' | null
type Source = { id: string; name: string }

export default function ObservePanel({ onMediaState }: { onMediaState: (value: MediaKind) => void }) {
  const [sources, setSources] = useState<Source[]>([])
  const [sourceId, setSourceId] = useState('')
  const [image, setImage] = useState('')
  const [imageLabel, setImageLabel] = useState('')
  const [question, setQuestion] = useState('What is on this screen?')
  const [answer, setAnswer] = useState('')
  const [transcript, setTranscript] = useState('')
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const recorder = useRef<MediaRecorder | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const timer = useRef<number | null>(null)

  useEffect(() => () => {
    if (timer.current) window.clearTimeout(timer.current)
    if (recorder.current?.state === 'recording') recorder.current.stop()
    stream.current?.getTracks().forEach((track) => track.stop())
    window.speechSynthesis?.cancel()
    onMediaState(null)
  }, [onMediaState])

  async function listSources() {
    setError('')
    try {
      const found = await window.jarvis?.listCaptureSources()
      if (!found) throw new Error('Open JARVIS in the desktop app.')
      setSources(found)
      setSourceId(found[0]?.id || '')
    } catch (cause) {
      setError(String(cause))
    }
  }

  async function captureScreen() {
    if (!sourceId) return
    setError('')
    onMediaState('screen')
    try {
      const data = await window.jarvis?.captureSource(sourceId)
      if (!data) throw new Error('Screen capture failed.')
      setImage(data)
      setImageLabel(sources.find((source) => source.id === sourceId)?.name || 'Screen')
      setAnswer('')
    } catch (cause) {
      setError(String(cause))
    } finally {
      onMediaState(null)
    }
  }

  async function captureCamera() {
    setError('')
    onMediaState('camera')
    let camera: MediaStream | null = null
    try {
      await window.jarvis?.grantMedia('video')
      camera = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      stream.current = camera
      const video = document.createElement('video')
      video.srcObject = camera
      await video.play()
      const canvas = document.createElement('canvas')
      const scale = Math.min(1, 1600 / video.videoWidth)
      canvas.width = Math.round(video.videoWidth * scale)
      canvas.height = Math.round(video.videoHeight * scale)
      canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
      setImage(canvas.toDataURL('image/jpeg', 0.85))
      setImageLabel('Camera frame')
      setAnswer('')
    } catch (cause) {
      setError(String(cause))
    } finally {
      camera?.getTracks().forEach((track) => track.stop())
      stream.current = null
      onMediaState(null)
    }
  }

  async function analyze() {
    if (!image || !question.trim()) return
    setBusy(true)
    setError('')
    try {
      const result = await api.vision(question.trim(), image)
      setAnswer(result.reply)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function startRecording() {
    setError('')
    setTranscript('')
    try {
      if (!MediaRecorder.isTypeSupported('audio/webm')) throw new Error('This microphone format is unavailable.')
      await window.jarvis?.grantMedia('audio')
      const microphone = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      stream.current = microphone
      const chunks: BlobPart[] = []
      const current = new MediaRecorder(microphone, { mimeType: 'audio/webm' })
      recorder.current = current
      current.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data) }
      current.onstop = async () => {
        microphone.getTracks().forEach((track) => track.stop())
        stream.current = null
        onMediaState(null)
        setRecording(false)
        if (!chunks.length) return
        setBusy(true)
        try {
          const blob = new Blob(chunks, { type: 'audio/webm' })
          const data = await new Promise<string>((resolve, reject) => {
            const reader = new FileReader()
            reader.onload = () => resolve(String(reader.result))
            reader.onerror = () => reject(new Error('Could not read recording'))
            reader.readAsDataURL(blob)
          })
          const result = await api.transcribe(data)
          setTranscript(result.text)
        } catch (cause) {
          setError(String(cause))
        } finally {
          setBusy(false)
        }
      }
      current.start()
      setRecording(true)
      onMediaState('mic')
      timer.current = window.setTimeout(() => current.state === 'recording' && current.stop(), 20000)
    } catch (cause) {
      stream.current?.getTracks().forEach((track) => track.stop())
      stream.current = null
      onMediaState(null)
      setError(String(cause))
    }
  }

  function stopRecording() {
    if (timer.current) window.clearTimeout(timer.current)
    if (recorder.current?.state === 'recording') recorder.current.stop()
  }

  async function askTranscript() {
    if (!transcript.trim()) return
    setBusy(true)
    setError('')
    try {
      const result = await api.command(transcript.trim())
      setAnswer(result.reply)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  function speak() {
    if (!answer || !window.speechSynthesis) return
    window.speechSynthesis.cancel()
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(answer))
  }

  return <div className="observe-layout">
    <section className="panel observe-card">
      <div className="panel-title"><div><span className="eyebrow">PUSH TO TALK</span><h2>Voice</h2></div><Mic size={19} /></div>
      <p>Record up to 20 seconds. Transcription runs locally; the recording is discarded afterward.</p>
      <button className={recording ? 'secondary-button' : 'primary-button'} onClick={recording ? stopRecording : startRecording} disabled={busy}>
        {recording ? <><Square size={16} /> Stop recording</> : <><Mic size={16} /> Start recording</>}
      </button>
      {recording && <div className="recording-indicator"><i /> Microphone active</div>}
      {transcript && <div className="observe-result"><label htmlFor="transcript">Transcript</label><textarea id="transcript" value={transcript} onChange={(event) => setTranscript(event.target.value)} rows={3} /><button className="secondary-button" onClick={askTranscript} disabled={busy}><Play size={15} /> Ask JARVIS</button></div>}
    </section>
    <section className="panel observe-card">
      <div className="panel-title"><div><span className="eyebrow">ONE FRAME AT A TIME</span><h2>Screen & camera</h2></div><Eye size={19} /></div>
      <p>Choose a screen or window, or capture one camera frame. Captures stay in memory and are sent only to your local Ollama model when you ask a question.</p>
      <div className="capture-actions"><button className="secondary-button" onClick={listSources}><Monitor size={16} /> Choose screen/window</button><button className="secondary-button" onClick={captureCamera}><Camera size={16} /> Capture camera</button></div>
      {sources.length > 0 && <div className="capture-picker"><select aria-label="Capture source" value={sourceId} onChange={(event) => setSourceId(event.target.value)}>{sources.map((source) => <option key={source.id} value={source.id}>{source.name}</option>)}</select><button className="primary-button" onClick={captureScreen}>Capture once</button></div>}
      {image && <div className="capture-preview"><div><strong>{imageLabel}</strong><button onClick={() => { setImage(''); setAnswer('') }} aria-label="Discard capture"><X size={16} /></button></div><img src={image} alt={'Captured ' + imageLabel} /><div className="capture-question"><input aria-label="Question about capture" value={question} onChange={(event) => setQuestion(event.target.value)} /><button className="primary-button" onClick={analyze} disabled={busy}>Ask about image</button></div></div>}
    </section>
    {(answer || error) && <section className="panel observe-answer">{error ? <p role="alert">{error}</p> : <><div><strong>JARVIS</strong><button className="text-button" onClick={speak}><Volume2 size={15} /> Speak</button></div><p>{answer}</p></>}</section>}
  </div>
}

