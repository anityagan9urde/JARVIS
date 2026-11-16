import { useState, type FormEvent } from 'react'

import { api } from '../api'
import { dateLabel, missionKind, nextHourInput } from '../format'
import type { Jarvis } from '../useJarvis'

function Schedule({ jarvis, close }: { jarvis: Jarvis; close: () => void }) {
  const [kind, setKind] = useState('briefing')
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const scheduled = String(form.get('scheduled_at') || '')
    if (!scheduled) return
    const access = String(form.get('access') || 'read-only')
    if (kind === 'codex' && access === 'workspace-write' &&
        !window.confirm('This Codex job may edit files in that folder. Schedule it?')) return
    if (await jarvis.action(() => api.createMission({
      title: String(form.get('title') || '').trim(),
      kind,
      scheduled_at: new Date(scheduled).toISOString(),
      repeat: String(form.get('repeat') || 'none'),
      workspace: kind === 'codex' ? String(form.get('workspace') || '').trim() : null,
      instructions: kind === 'codex' ? String(form.get('instructions') || '').trim() : null,
      access,
      resume_latest: kind === 'codex' && form.get('resume_latest') === 'on',
    }))) close()
  }
  return (
    <form className="editor" onSubmit={save}>
      <label>Name<input name="title" required maxLength={160} placeholder="Morning briefing" autoFocus /></label>
      <div className="editor-pair">
        <label>What it does<select name="kind" value={kind} onChange={(event) => setKind(event.target.value)}><option value="briefing">Prepare a briefing</option><option value="task_review">Review open tasks</option><option value="codex">Run Codex in a folder</option></select></label>
        <label>Run at<input type="datetime-local" name="scheduled_at" required defaultValue={nextHourInput()} /></label>
        <label>Repeat<select name="repeat" defaultValue="none"><option value="none">Once</option><option value="daily">Every day</option></select></label>
      </div>
      {kind === 'codex' && (
        <>
          <label>Folder<input name="workspace" required placeholder="C:\Users\admin\Projects\my-project" /></label>
          <label>Instructions for Codex<textarea name="instructions" rows={3} required placeholder="Review the backlog, fix the top issue, and run the tests." /></label>
          <div className="editor-pair">
            <label>Access<select name="access" defaultValue="read-only"><option value="read-only">Read only</option><option value="workspace-write">May edit files</option></select></label>
            <label className="check"><input type="checkbox" name="resume_latest" /> Continue the last Codex session there</label>
          </div>
          <p className="view-note">Codex is a cloud service and uses your own account. JARVIS runs it only when a mission like this says so.</p>
        </>
      )}
      <div className="editor-actions"><button type="submit">Schedule</button><button type="button" onClick={close}>Cancel</button></div>
    </form>
  )
}

export function Missions({ jarvis }: { jarvis: Jarvis }) {
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="view">
      <h2>Missions</h2>
      <p className="view-note">Work that runs on a schedule. Anything missed runs when JARVIS next starts.</p>
      {adding ? <Schedule jarvis={jarvis} close={() => setAdding(false)} /> : <p><button className="plain-action" onClick={() => setAdding(true)}>Schedule a mission</button></p>}
      {jarvis.upcoming.length === 0 && !adding && <p className="empty">Nothing is scheduled.</p>}
      <ul className="rows plain">
        {jarvis.upcoming.map((mission) => (
          <li key={mission.id} className="row">
            <div className="row-body">
              <span className="row-title static">{mission.title}</span>
              <p className="row-meta">
                <span>{missionKind(mission.kind)}</span><span>{dateLabel(mission.scheduled_at)}</span><span>{mission.repeat === 'daily' ? 'every day' : 'once'}</span>
                <button onClick={() => void jarvis.action(() => api.runMission(mission.id))}>Run now</button>
                <button className="danger" onClick={() => { if (window.confirm('Delete mission "' + mission.title + '" and its history?')) void jarvis.action(() => api.deleteMission(mission.id)) }}>Delete</button>
              </p>
            </div>
          </li>
        ))}
      </ul>
      {jarvis.data.runs.length > 0 && (
        <>
          <h3>Recent runs</h3>
          <ul className="rows plain">
            {jarvis.data.runs.slice(0, 12).map((run) => (
              <li key={run.id} className={run.status === 'failed' ? 'row failed' : 'row'}>
                <div className="row-body">
                  <button className="row-title" aria-expanded={open === run.id} onClick={() => setOpen(open === run.id ? null : run.id)}>{jarvis.data.missions.find((mission) => mission.id === run.mission_id)?.title || 'Mission'}</button>
                  <p className="row-meta"><span>{dateLabel(run.started_at)}</span><span>{run.status}</span></p>
                  {open === run.id && <pre className="output">{run.error || run.output || 'This run produced no output.'}</pre>}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

export function Activity({ jarvis }: { jarvis: Jarvis }) {
  return (
    <div className="view">
      <h2>Activity</h2>
      <p className="view-note">What changed on this computer, newest first.</p>
      {jarvis.data.events.length === 0 && <p className="empty">Nothing has happened yet.</p>}
      <ul className="rows plain">
        {jarvis.data.events.map((item) => (
          <li key={item.id} className="row"><div className="row-body"><span className="row-title static">{item.summary}</span><p className="row-meta"><span>{dateLabel(item.created_at)}</span><span>{item.kind}</span></p></div></li>
        ))}
      </ul>
    </div>
  )
}
