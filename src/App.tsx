import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  Activity, ArrowUpRight, CalendarDays, Check, CheckCircle2, ChevronRight,
  Clock3, Command, Cpu, Goal as GoalIcon, LayoutDashboard, ListTodo,
  MicOff, Mic, MonitorOff, Monitor, CameraOff, Camera, Eye, Play, Plus, Radio, RotateCcw, Send,
  ShieldCheck, Sparkles, Target, Trash2, X,
} from 'lucide-react'
import { api } from './api'
import ObservePanel from './ObservePanel'
import type { AppState, Goal, Mission, Run, SystemStatus, Task } from './types'

type Page = 'today' | 'goals' | 'missions' | 'observe' | 'activity'
const emptyState: AppState = { goals: [], tasks: [], missions: [], runs: [], events: [] }

function dateLabel(value: string | null, withTime = true) {
  if (!value) return 'No date'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return date.toLocaleString('en-IN', withTime
    ? { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' })
}

function datetimeInput(value: string | null) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function nextHourInput() {
  const date = new Date()
  date.setHours(date.getHours() + 1, 0, 0, 0)
  return datetimeInput(date.toISOString())
}

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

function priorityLabel(value: number) {
  return value === 1 ? 'High' : value === 2 ? 'Normal' : 'Low'
}

export default function App() {
  const [page, setPage] = useState<Page>('today')
  const [data, setData] = useState<AppState>(emptyState)
  const [system, setSystem] = useState<SystemStatus | null>(null)
  const [clock, setClock] = useState(new Date())
  const [error, setError] = useState('')
  const [taskModal, setTaskModal] = useState<Task | 'new' | null>(null)
  const [goalModal, setGoalModal] = useState<Goal | 'new' | null>(null)
  const [missionModal, setMissionModal] = useState(false)
  const [missionKind, setMissionKind] = useState('briefing')
  const [mediaActive, setMediaActive] = useState<'mic' | 'camera' | 'screen' | null>(null)
  const [selectedRun, setSelectedRun] = useState<Run | null>(null)
  const [commandText, setCommandText] = useState('')
  const [commandBusy, setCommandBusy] = useState(false)
  const [responses, setResponses] = useState<{ question: string; reply: string }[]>([])

  const refresh = useCallback(async () => {
    try {
      setData(await api.state())
      setError('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'JARVIS data is unavailable')
    }
  }, [])

  useEffect(() => {
    void refresh()
    void api.system().then(setSystem).catch(() => setSystem(null))
    const dataTimer = window.setInterval(() => { void refresh() }, 10000)
    const clockTimer = window.setInterval(() => setClock(new Date()), 30000)
    const systemTimer = window.setInterval(() => {
      void api.system().then(setSystem).catch(() => setSystem(null))
    }, 20000)
    return () => {
      window.clearInterval(dataTimer)
      window.clearInterval(clockTimer)
      window.clearInterval(systemTimer)
    }
  }, [refresh])

  const openTasks = useMemo(() => data.tasks.filter((task) => task.status === 'open'), [data.tasks])
  const activeGoals = useMemo(() => data.goals.filter((goal) => goal.status === 'active'), [data.goals])
  const upcoming = useMemo(() => data.missions.filter((mission) => mission.status === 'scheduled'), [data.missions])
  const focus = openTasks[0]

  async function action(operation: () => Promise<unknown>) {
    try {
      await operation()
      await refresh()
      setError('')
      return true
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The action failed')
      return false
    }
  }

  async function saveTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const due = String(form.get('due_at') || '')
    const body = {
      title: String(form.get('title') || '').trim(),
      goal_id: String(form.get('goal_id') || '') || null,
      notes: String(form.get('notes') || ''),
      priority: Number(form.get('priority') || 2),
      due_at: due ? new Date(due).toISOString() : null,
    }
    if (!body.title) return
    const editing = taskModal
    if (await action(() => editing && editing !== 'new'
      ? api.patchTask(editing.id, body)
      : api.createTask(body))) setTaskModal(null)
  }

  async function saveGoal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = {
      title: String(form.get('title') || '').trim(),
      description: String(form.get('description') || ''),
      target_date: String(form.get('target_date') || '') || null,
    }
    if (!body.title) return
    const editing = goalModal
    if (await action(() => editing && editing !== 'new'
      ? api.patchGoal(editing.id, body)
      : api.createGoal(body))) setGoalModal(null)
  }

  async function saveMission(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const scheduled = String(form.get('scheduled_at') || '')
    if (!scheduled) return
    const kind = String(form.get('kind') || 'briefing')
    const access = String(form.get('access') || 'read-only')
    if (kind === 'codex' && access === 'workspace-write' &&
        !window.confirm('This scheduled Codex mission may edit files in the selected workspace. Schedule it?')) return
    if (await action(() => api.createMission({
      title: String(form.get('title') || '').trim(),
      kind,
      scheduled_at: new Date(scheduled).toISOString(),
      repeat: String(form.get('repeat') || 'none'),
      workspace: kind === 'codex' ? String(form.get('workspace') || '').trim() : null,
      instructions: kind === 'codex' ? String(form.get('instructions') || '').trim() : null,
      access,
      resume_latest: kind === 'codex' && form.get('resume_latest') === 'on',
    }))) setMissionModal(false)
  }

  async function sendCommand(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const question = commandText.trim()
    if (!question || commandBusy) return
    setCommandBusy(true)
    setCommandText('')
    try {
      const result = await api.command(question)
      setResponses((previous) => [{ question, reply: result.reply }, ...previous].slice(0, 8))
      if (result.changed) await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Command failed')
    } finally {
      setCommandBusy(false)
    }
  }

  function removeTask(task: Task) {
    if (window.confirm('Delete task "' + task.title + '"?')) void action(() => api.deleteTask(task.id))
  }

  function removeGoal(goal: Goal) {
    if (window.confirm('Delete goal "' + goal.title + '"? Its tasks will remain unassigned.')) {
      void action(() => api.deleteGoal(goal.id))
    }
  }

  function removeMission(mission: Mission) {
    if (window.confirm('Delete mission "' + mission.title + '" and its run history?')) {
      void action(() => api.deleteMission(mission.id))
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><span /></div><div><strong>JARVIS</strong><small>Personal command center</small></div></div>
        <nav aria-label="Main navigation">
          {([
            ['today', LayoutDashboard, 'Today'],
            ['goals', Target, 'Goals & tasks'],
            ['missions', Radio, 'Missions'],
            ['observe', Eye, 'Observe'],
            ['activity', Activity, 'Activity'],
          ] as const).map(([id, Icon, label]) => (
            <button key={id} className={'nav-item ' + (page === id ? 'selected' : '')} onClick={() => setPage(id)}>
              <Icon size={18} strokeWidth={1.8} /><span>{label}</span>{page === id && <span className="nav-indicator" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="system-card">
            <div className="system-card-top"><Cpu size={16} /><span>Local model</span><i className={system?.ollama === 'online' ? 'dot on' : 'dot'} /></div>
            <strong>{system?.ollama === 'online' ? system.model_installed ? 'Ready' : 'Model missing' : 'Offline'}</strong>
            <small>{system?.ollama === 'online' ? system.model : 'Install Ollama to enable AI chat'}</small>
          </div>
          <div className="sidebar-foot"><ShieldCheck size={14} /> Codex {system?.codex_available ? 'ready' : 'unavailable'} <span>v0.2</span></div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-left"><span className="eyebrow">COMMAND STATUS</span><span className="divider" /><span className="pulse"><i className="dot on" /> SYSTEM READY</span></div>
          <div className="topbar-right">
            <span title={mediaActive === 'mic' ? 'Microphone is active' : 'Microphone is off'}>{mediaActive === 'mic' ? <Mic size={15} /> : <MicOff size={15} />} Mic {mediaActive === 'mic' ? 'on' : 'off'}</span>
            <span title={mediaActive === 'camera' ? 'Camera is active' : 'Camera is off'}>{mediaActive === 'camera' ? <Camera size={15} /> : <CameraOff size={15} />} Camera {mediaActive === 'camera' ? 'on' : 'off'}</span>
            <span title={mediaActive === 'screen' ? 'Screen capture is active' : 'Screen capture is off'}>{mediaActive === 'screen' ? <Monitor size={15} /> : <MonitorOff size={15} />} Screen {mediaActive === 'screen' ? 'on' : 'off'}</span>
            <time>{clock.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</time>
          </div>
        </header>
        {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error"><X size={16} /></button></div>}
        <main>
          {page === 'today' && (
            <>
              <div className="page-heading today-heading">
                <div><p className="kicker">{clock.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p><h1>{greeting()}, sir.</h1><p className="subhead">Here is what needs your attention today.</p></div>
                <button className="primary-button" onClick={() => setTaskModal('new')}><Plus size={17} /> Add task</button>
              </div>

              <section className="focus-strip">
                <div className="focus-symbol"><GoalIcon size={24} strokeWidth={1.6} /></div>
                <div><span className="eyebrow">CURRENT FOCUS</span><h2>{focus ? focus.title : 'Choose your next action'}</h2><p>{focus ? (focus.goal_id ? data.goals.find((goal) => goal.id === focus.goal_id)?.title || 'Personal task' : 'Personal task') : 'Add a task to start building today’s plan.'}</p></div>
                {focus && <button className="focus-complete" onClick={() => void action(() => api.patchTask(focus.id, { status: 'done' }))}><Check size={17} /> Complete</button>}
              </section>

              <div className="stats-row">
                <div><span>Open tasks</span><strong>{openTasks.length.toString().padStart(2, '0')}</strong><small>Items in your queue</small></div>
                <div><span>Active goals</span><strong>{activeGoals.length.toString().padStart(2, '0')}</strong><small>Outcomes in progress</small></div>
                <div><span>Next mission</span><strong className="stat-time">{upcoming[0] ? dateLabel(upcoming[0].scheduled_at) : 'None'}</strong><small>{upcoming[0]?.title || 'Schedule your first run'}</small></div>
              </div>

              <div className="dashboard-grid">
                <section className="panel task-panel">
                  <div className="panel-title"><div><span className="eyebrow">TODAY'S QUEUE</span><h2>Priority tasks</h2></div><button className="text-button" onClick={() => setPage('goals')}>View all <ChevronRight size={15} /></button></div>
                  {openTasks.length ? <div className="task-list">{openTasks.slice(0, 6).map((task) => <TaskRow key={task.id} task={task} onDone={() => void action(() => api.patchTask(task.id, { status: 'done' }))} onEdit={() => setTaskModal(task)} />)}</div> : <Empty icon={<ListTodo size={28} />} title="A clear queue" text="Add a task, or ask JARVIS to create one." action={() => setTaskModal('new')} actionLabel="Add a task" />}
                </section>
                <section className="panel command-panel">
                  <div className="panel-title"><div><span className="eyebrow">COMMAND</span><h2>Ask JARVIS</h2></div><div className="command-orb"><Sparkles size={18} /></div></div>
                  <p className="command-intro">Turn an idea into a task, ask for a briefing, or think through your next step.</p>
                  <div className="suggestions"><button onClick={() => setCommandText("What's next")}>What's next?</button><button onClick={() => setCommandText('Add task ')}>Add a task</button><button onClick={() => setCommandText('Create goal ')}>Create a goal</button></div>
                  {responses.length > 0 && <div className="response-block"><span>You asked: {responses[0].question}</span><p>{responses[0].reply}</p></div>}
                  <form className="command-form" onSubmit={sendCommand}><label className="sr-only" htmlFor="command-input">Command</label><input id="command-input" value={commandText} onChange={(event) => setCommandText(event.target.value)} placeholder="Type a command..." /><button disabled={commandBusy || !commandText.trim()} aria-label="Send command"><Send size={18} /></button></form>
                  <p className="command-foot">{system?.ollama === 'online' && system.model_installed ? 'Using local model for open questions' : 'Task and goal commands work without a model'}</p>
                </section>
              </div>

              <section className="panel lower-panel">
                <div className="panel-title"><div><span className="eyebrow">AUTOMATION</span><h2>Mission control</h2></div><button className="text-button" onClick={() => setPage('missions')}>Open missions <ArrowUpRight size={15} /></button></div>
                {upcoming.length ? <div className="mission-preview">{upcoming.slice(0, 3).map((mission) => <div key={mission.id}><span className="mission-icon"><Radio size={17} /></span><div><strong>{mission.title}</strong><small>{mission.kind === 'briefing' ? 'Briefing' : mission.kind === 'codex' ? 'Codex task' : 'Task review'} · {mission.repeat === 'daily' ? 'Daily' : 'Once'}</small></div><time>{dateLabel(mission.scheduled_at)}</time></div>)}</div> : <div className="compact-empty">No missions scheduled. Create one to prepare a briefing or review your tasks automatically. <button onClick={() => setMissionModal(true)}>Schedule mission</button></div>}
              </section>
            </>
          )}

          {page === 'goals' && (
            <>
              <div className="page-heading"><div><p className="kicker">YOUR DIRECTION</p><h1>Goals & tasks</h1><p className="subhead">Turn outcomes into work you can finish.</p></div><div className="heading-actions"><button className="secondary-button" onClick={() => setGoalModal('new')}><Plus size={17} /> New goal</button><button className="primary-button" onClick={() => setTaskModal('new')}><Plus size={17} /> Add task</button></div></div>
              <div className="goals-layout">
                <section className="panel">
                  <div className="panel-title"><div><span className="eyebrow">OUTCOMES</span><h2>Goals <em>{activeGoals.length}</em></h2></div></div>
                  {data.goals.length ? <div className="goal-list">{data.goals.map((goal) => {
                    const goalTasks = data.tasks.filter((task) => task.goal_id === goal.id)
                    const done = goalTasks.filter((task) => task.status === 'done').length
                    return <div className="goal-item" key={goal.id}><div className="goal-top"><span className={'goal-status ' + goal.status}>{goal.status}</span><div><button aria-label={'Edit ' + goal.title} onClick={() => setGoalModal(goal)}>Edit</button><button aria-label={'Delete ' + goal.title} onClick={() => removeGoal(goal)}><Trash2 size={15} /></button></div></div><h3>{goal.title}</h3>{goal.description && <p>{goal.description}</p>}<div className="goal-progress"><span style={{ width: goalTasks.length ? (done / goalTasks.length * 100) + '%' : '0%' }} /></div><div className="goal-meta"><span>{done}/{goalTasks.length} tasks done</span><span>{goal.target_date ? 'Target ' + dateLabel(goal.target_date, false) : 'No target date'}</span></div><button className="goal-toggle" onClick={() => void action(() => api.patchGoal(goal.id, { status: goal.status === 'completed' ? 'active' : 'completed' }))}>{goal.status === 'completed' ? 'Reopen goal' : 'Mark complete'}</button></div>
                  })}</div> : <Empty icon={<Target size={28} />} title="Set a direction" text="Create a goal, then connect tasks to it." action={() => setGoalModal('new')} actionLabel="New goal" />}
                </section>
                <section className="panel">
                  <div className="panel-title"><div><span className="eyebrow">ACTION LIST</span><h2>Tasks <em>{openTasks.length} open</em></h2></div></div>
                  {data.tasks.length ? <div className="task-list">{data.tasks.map((task) => <TaskRow key={task.id} task={task} onDone={() => void action(() => api.patchTask(task.id, { status: task.status === 'open' ? 'done' : 'open' }))} onEdit={() => setTaskModal(task)} onDelete={() => removeTask(task)} goal={data.goals.find((goal) => goal.id === task.goal_id)?.title} />)}</div> : <Empty icon={<ListTodo size={28} />} title="No tasks yet" text="Add the first step toward a goal." action={() => setTaskModal('new')} actionLabel="Add task" />}
                </section>
              </div>
            </>
          )}

          {page === 'missions' && (
            <>
              <div className="page-heading"><div><p className="kicker">AUTOMATION</p><h1>Missions</h1><p className="subhead">Scheduled work with a clear result for every run.</p></div><button className="primary-button" onClick={() => setMissionModal(true)}><Plus size={17} /> Schedule mission</button></div>
              <div className="missions-layout">
                <section className="panel">
                  <div className="panel-title"><div><span className="eyebrow">SCHEDULE</span><h2>Upcoming</h2></div></div>
                  {upcoming.length ? <div className="mission-list">{upcoming.map((mission) => <div className="mission-row" key={mission.id}><div className="mission-icon"><Radio size={20} /></div><div className="mission-content"><h3>{mission.title}</h3><p>{mission.kind === 'briefing' ? 'Daily briefing' : mission.kind === 'codex' ? 'Codex in ' + (mission.workspace || 'workspace') : 'Task review'} <span>·</span> {mission.repeat === 'daily' ? 'Repeats daily' : 'Runs once'}</p><time><Clock3 size={14} /> {dateLabel(mission.scheduled_at)}</time></div><div className="mission-actions"><button title="Run now" aria-label={'Run ' + mission.title + ' now'} onClick={() => void action(() => api.runMission(mission.id))}><Play size={17} /></button><button title="Delete" aria-label={'Delete ' + mission.title} onClick={() => removeMission(mission)}><Trash2 size={17} /></button></div></div>)}</div> : <Empty icon={<CalendarDays size={28} />} title="Nothing scheduled" text="Schedule a briefing or task review. Due work runs when JARVIS starts." action={() => setMissionModal(true)} actionLabel="Schedule mission" />}
                </section>
                <section className="panel">
                  <div className="panel-title"><div><span className="eyebrow">RESULTS</span><h2>Recent runs</h2></div></div>
                  {data.runs.length ? <div className="run-list">{data.runs.map((run) => <button key={run.id} className="run-row" onClick={() => setSelectedRun(run)}><span className={'run-symbol ' + run.status}>{run.status === 'completed' ? <Check size={16} /> : <Clock3 size={16} />}</span><span><strong>{data.missions.find((mission) => mission.id === run.mission_id)?.title || 'Mission'}</strong><small>{dateLabel(run.started_at)} · {run.status}</small></span><ChevronRight size={16} /></button>)}</div> : <div className="compact-empty">Completed mission results will appear here.</div>}
                </section>
              </div>
            </>
          )}

          {page === 'observe' && (
            <>
              <div className="page-heading"><div><p className="kicker">EXPLICIT INPUT</p><h1>Observe</h1><p className="subhead">Speak, show a window, or capture one camera frame when you choose.</p></div></div>
              <ObservePanel onMediaState={setMediaActive} />
            </>
          )}

          {page === 'activity' && (
            <>
              <div className="page-heading"><div><p className="kicker">AUDIT TRAIL</p><h1>Activity</h1><p className="subhead">A record of changes and completed work on this PC.</p></div><button className="secondary-button" onClick={() => void refresh()}><RotateCcw size={16} /> Refresh</button></div>
              <section className="panel activity-panel"><div className="panel-title"><div><span className="eyebrow">EVENT LOG</span><h2>Recent activity</h2></div></div>{data.events.length ? <div className="event-list">{data.events.map((item) => <div className="event-row" key={item.id}><span className="event-node" /><div><strong>{item.summary}</strong><small>{item.kind}</small></div><time>{dateLabel(item.created_at)}</time></div>)}</div> : <Empty icon={<Activity size={28} />} title="Quiet so far" text="Your changes and mission runs will appear here." />}</section>
            </>
          )}
        </main>
      </div>

      {taskModal && <div className="modal-backdrop" onMouseDown={() => setTaskModal(null)}><div className="modal" role="dialog" aria-modal="true" aria-labelledby="task-modal-title" onMouseDown={(event) => event.stopPropagation()}><div className="modal-head"><div><span className="eyebrow">ACTION</span><h2 id="task-modal-title">{taskModal === 'new' ? 'Add task' : 'Edit task'}</h2></div><button onClick={() => setTaskModal(null)} aria-label="Close"><X size={20} /></button></div><form key={taskModal === 'new' ? 'new' : taskModal.id} onSubmit={saveTask}><label>Task name<input name="title" autoFocus required maxLength={200} defaultValue={taskModal === 'new' ? '' : taskModal.title} placeholder="What needs to be done?" /></label><label>Goal<select name="goal_id" defaultValue={taskModal === 'new' ? '' : taskModal.goal_id || ''}><option value="">Personal task</option>{data.goals.map((goal) => <option value={goal.id} key={goal.id}>{goal.title}</option>)}</select></label><div className="form-pair"><label>Priority<select name="priority" defaultValue={taskModal === 'new' ? '2' : String(taskModal.priority)}><option value="1">High</option><option value="2">Normal</option><option value="3">Low</option></select></label><label>Due<input type="datetime-local" name="due_at" defaultValue={taskModal === 'new' ? '' : datetimeInput(taskModal.due_at)} /></label></div><label>Notes<textarea name="notes" rows={3} defaultValue={taskModal === 'new' ? '' : taskModal.notes} placeholder="Context that will help later" /></label><div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setTaskModal(null)}>Cancel</button><button className="primary-button" type="submit">Save task</button></div></form></div></div>}

      {goalModal && <div className="modal-backdrop" onMouseDown={() => setGoalModal(null)}><div className="modal" role="dialog" aria-modal="true" aria-labelledby="goal-modal-title" onMouseDown={(event) => event.stopPropagation()}><div className="modal-head"><div><span className="eyebrow">DIRECTION</span><h2 id="goal-modal-title">{goalModal === 'new' ? 'New goal' : 'Edit goal'}</h2></div><button onClick={() => setGoalModal(null)} aria-label="Close"><X size={20} /></button></div><form key={goalModal === 'new' ? 'new' : goalModal.id} onSubmit={saveGoal}><label>Goal name<input name="title" autoFocus required maxLength={160} defaultValue={goalModal === 'new' ? '' : goalModal.title} placeholder="What outcome are you working toward?" /></label><label>Description<textarea name="description" rows={3} defaultValue={goalModal === 'new' ? '' : goalModal.description} placeholder="Why this matters and what done looks like" /></label><label>Target date<input type="date" name="target_date" defaultValue={goalModal === 'new' ? '' : goalModal.target_date || ''} /></label><div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setGoalModal(null)}>Cancel</button><button className="primary-button" type="submit">Save goal</button></div></form></div></div>}

      {missionModal && <div className="modal-backdrop" onMouseDown={() => setMissionModal(false)}><div className="modal" role="dialog" aria-modal="true" aria-labelledby="mission-modal-title" onMouseDown={(event) => event.stopPropagation()}><div className="modal-head"><div><span className="eyebrow">AUTOMATION</span><h2 id="mission-modal-title">Schedule mission</h2></div><button onClick={() => setMissionModal(false)} aria-label="Close"><X size={20} /></button></div><form onSubmit={saveMission}><label>Mission name<input name="title" autoFocus required maxLength={160} placeholder="e.g. Morning briefing" /></label><label>Action<select name="kind" value={missionKind} onChange={(event) => setMissionKind(event.target.value)}><option value="briefing">Prepare daily briefing</option><option value="task_review">Review open tasks</option><option value="codex">Run Codex in a workspace</option></select></label>{missionKind === 'codex' && <><label>Workspace path<input name="workspace" required placeholder="C:\Users\admin\Projects\my-project" /></label><label>Codex instructions<textarea name="instructions" rows={4} required placeholder="Review the backlog, implement the top issue, and run tests." /></label><label>Access<select name="access" defaultValue="read-only"><option value="read-only">Read only: research and plan</option><option value="workspace-write">Workspace write: may edit files</option></select></label><label className="checkbox-label"><input type="checkbox" name="resume_latest" /> Resume latest Codex session in this workspace</label><p className="form-note">Codex uses your existing account and its own limits. JARVIS runs it once at the scheduled time and records the result. Interrupted code changes are never replayed automatically.</p></>}<div className="form-pair"><label>Run at<input type="datetime-local" name="scheduled_at" required defaultValue={nextHourInput()} /></label><label>Repeat<select name="repeat" defaultValue="none"><option value="none">Once</option><option value="daily">Daily</option></select></label></div><p className="form-note">JARVIS runs due missions while it is active and catches up after startup.</p><div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setMissionModal(false)}>Cancel</button><button className="primary-button" type="submit">Schedule</button></div></form></div></div>}

      {selectedRun && <div className="modal-backdrop" onMouseDown={() => setSelectedRun(null)}><div className="modal run-modal" role="dialog" aria-modal="true" aria-labelledby="run-modal-title" onMouseDown={(event) => event.stopPropagation()}><div className="modal-head"><div><span className="eyebrow">MISSION RESULT</span><h2 id="run-modal-title">{data.missions.find((mission) => mission.id === selectedRun.mission_id)?.title || 'Mission run'}</h2></div><button onClick={() => setSelectedRun(null)} aria-label="Close"><X size={20} /></button></div><div className="run-detail-meta"><span className={'run-status ' + selectedRun.status}>{selectedRun.status}</span><span>{dateLabel(selectedRun.started_at)}</span></div><pre>{selectedRun.error || selectedRun.output || 'This run has no output yet.'}</pre><div className="modal-actions"><button className="secondary-button" onClick={() => setSelectedRun(null)}>Close</button></div></div></div>}
    </div>
  )
}

function TaskRow({ task, onDone, onEdit, onDelete, goal }: { task: Task; onDone: () => void; onEdit: () => void; onDelete?: () => void; goal?: string }) {
  return <div className={'task-row ' + (task.status === 'done' ? 'finished' : '')}>
    <button className="task-check" onClick={onDone} aria-label={(task.status === 'done' ? 'Reopen ' : 'Complete ') + task.title}>{task.status === 'done' ? <CheckCircle2 size={20} /> : <span />}</button>
    <div className="task-main"><button className="task-name" onClick={onEdit}>{task.title}</button><div className="task-meta">{goal && <span>{goal}</span>}<span className={'priority priority-' + task.priority}>{priorityLabel(task.priority)}</span>{task.due_at && <span>{dateLabel(task.due_at)}</span>}</div></div>
    {onDelete && <button className="row-delete" aria-label={'Delete ' + task.title} onClick={onDelete}><Trash2 size={16} /></button>}
  </div>
}

function Empty({ icon, title, text, action, actionLabel }: { icon: React.ReactNode; title: string; text: string; action?: () => void; actionLabel?: string }) {
  return <div className="empty-state"><div className="empty-icon">{icon}</div><h3>{title}</h3><p>{text}</p>{action && <button onClick={action}>{actionLabel} <ArrowUpRight size={14} /></button>}</div>
}

