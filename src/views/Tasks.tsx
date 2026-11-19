import { useState, type FormEvent } from 'react'

import { api } from '../api'
import { dateLabel, datetimeInput, greeting, missionKind, priorityLabel } from '../format'
import type { Goal, Task } from '../types'
import { nextStep, stepProgress, taskTree } from '../taskTree'
import { useHealth, type Jarvis } from '../useJarvis'

function AddLine({ label, placeholder, onAdd }: { label: string; placeholder: string; onAdd: (title: string) => Promise<boolean> }) {
  const [text, setText] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault()
    const title = text.trim()
    if (title && await onAdd(title)) setText('')
  }
  return (
    <form className="add-line" onSubmit={submit}>
      <label className="sr-only" htmlFor={'add-' + label}>{label}</label>
      <input id={'add-' + label} value={text} onChange={(event) => setText(event.target.value)} placeholder={placeholder} maxLength={200} />
      {text.trim() && <button type="submit">Add</button>}
    </form>
  )
}

function TaskEditor({ task, goals, jarvis, close }: { task: Task; goals: Goal[]; jarvis: Jarvis; close: () => void }) {
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const due = String(form.get('due_at') || '')
    const title = String(form.get('title') || '').trim()
    if (!title) return
    if (await jarvis.action(() => api.patchTask(task.id, {
      title,
      goal_id: String(form.get('goal_id') || '') || null,
      notes: String(form.get('notes') || ''),
      priority: Number(form.get('priority') || 2),
      due_at: due ? new Date(due).toISOString() : null,
    }))) close()
  }
  function remove() {
    if (window.confirm('Delete task "' + task.title + '"?')) void jarvis.action(() => api.deleteTask(task.id)).then(close)
  }
  return (
    <form className="editor" onSubmit={save}>
      <label>Task<input name="title" defaultValue={task.title} required maxLength={200} autoFocus /></label>
      <div className="editor-pair">
        <label>Goal<select name="goal_id" defaultValue={task.goal_id || ''}><option value="">None</option>{goals.map((goal) => <option key={goal.id} value={goal.id}>{goal.title}</option>)}</select></label>
        <label>Priority<select name="priority" defaultValue={String(task.priority)}><option value="1">High</option><option value="2">Normal</option><option value="3">Low</option></select></label>
        <label>Due<input type="datetime-local" name="due_at" defaultValue={datetimeInput(task.due_at)} /></label>
      </div>
      <label>Notes<textarea name="notes" rows={2} defaultValue={task.notes} /></label>
      <div className="editor-actions"><button type="submit">Save</button><button type="button" onClick={close}>Cancel</button><button type="button" className="danger" onClick={remove}>Delete</button></div>
    </form>
  )
}

export function TaskRows({ tasks, jarvis, editable = true }: { tasks: Task[]; jarvis: Jarvis; editable?: boolean }) {
  const [editing, setEditing] = useState<string | null>(null)
  const [adding, setAdding] = useState<string | null>(null)
  return (
    <ul className="rows">
      {taskTree(tasks, jarvis.data.tasks).map(({ task, steps }) => {
        const goal = jarvis.data.goals.find((item) => item.id === task.goal_id)?.title
        const done = task.status === 'done'
        const progress = stepProgress(steps)
        return (
          <li key={task.id} className={done ? 'row done' : 'row'}>
            <button className="tick" aria-label={(done ? 'Reopen ' : 'Complete ') + task.title} aria-pressed={done}
              onClick={() => void jarvis.action(() => api.patchTask(task.id, { status: done ? 'open' : 'done' }))} />
            <div className="row-body">
              {editing === task.id && editable
                ? <TaskEditor task={task} goals={jarvis.data.goals} jarvis={jarvis} close={() => setEditing(null)} />
                : <>
                    <button className="row-title" disabled={!editable} onClick={() => setEditing(task.id)}>{task.title}</button>
                    <p className="row-meta">
                      {task.priority !== 2 && <span className={'priority-' + task.priority}>{priorityLabel(task.priority)} priority</span>}
                      {task.due_at && <span>due {dateLabel(task.due_at)}</span>}
                      {goal && <span>{goal}</span>}
                      {progress && <span>{progress}</span>}
                      {editable && !done && !task.parent_id && (
                        <button className={adding === task.id ? '' : 'step-toggle'} onClick={() => setAdding(adding === task.id ? null : task.id)}>{adding === task.id ? 'close' : 'add a step'}</button>
                      )}
                    </p>
                  </>}
              {(steps.length > 0 || adding === task.id) && (
                <ul className="rows steps" aria-label={'Steps of ' + task.title}>
                  {steps.map((step) => {
                    const stepDone = step.status === 'done'
                    return (
                      <li key={step.id} className={stepDone ? 'row done' : 'row'}>
                        <button className="tick" aria-label={(stepDone ? 'Reopen ' : 'Complete ') + step.title} aria-pressed={stepDone}
                          onClick={() => void jarvis.action(() => api.patchTask(step.id, { status: stepDone ? 'open' : 'done' }))} />
                        <div className="row-body">
                          {editing === step.id && editable
                            ? <TaskEditor task={step} goals={jarvis.data.goals} jarvis={jarvis} close={() => setEditing(null)} />
                            : <button className="row-title" disabled={!editable} onClick={() => setEditing(step.id)}>{step.title}</button>}
                        </div>
                      </li>
                    )
                  })}
                  {adding === task.id && (
                    <li className="row step-add">
                      <AddLine label={'step-' + task.id} placeholder={'Add a step to ' + task.title}
                        onAdd={(title) => jarvis.action(() => api.createTask({ title, parent_id: task.id }))} />
                    </li>
                  )}
                </ul>
              )}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

/** One line of health for the resting screen: time at the desk, reminders, the sleep alarm. */
function HealthLine() {
  const health = useHealth()
  const today = health?.trends[health.trends.length - 1]
  if (!health || (!today?.sitting_minutes && !health.armed)) return null
  const parts: string[] = []
  if (today?.sitting_minutes) parts.push('At the desk ' + duration(today.sitting_minutes) + ' today')
  if (today?.nudges) parts.push(today.nudges + (today.nudges === 1 ? ' reminder' : ' reminders'))
  if (health.armed) parts.push('keep me awake is on')
  const text = parts.join(', ')
  return <p className="glance-health">{text.charAt(0).toUpperCase() + text.slice(1)}.</p>
}

function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return hours ? hours + ' h' + (rest ? ' ' + rest + ' min' : '') : rest + ' min'
}

/** The short version of today, shown beside the resting orb. */
export function TodayGlance({ jarvis }: { jarvis: Jarvis }) {
  const [focusNode, ...restNodes] = taskTree(jarvis.openTasks, jarvis.data.tasks)
  const focus = focusNode?.task
  const rest = restNodes.map((node) => node.task)
  const step = focusNode ? nextStep(focusNode.steps) : undefined
  const next = jarvis.upcoming[0]
  return (
    <div className="glance">
      <p className="glance-date">{jarvis.clock.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
      <h1>{greeting()}.</h1>
      {jarvis.weather?.air.pm25 != null && (
        <p className={'glance-air band-' + (jarvis.weather.air.band ?? '').replace(' ', '-')}>
          Air {jarvis.weather.air.band}, AQI {jarvis.weather.air.india_aqi}{jarvis.weather.weather ? '. ' + Math.round(jarvis.weather.weather.now.temperature) + '°C outside' : ''}{jarvis.weather.air.agreement === 'single' ? ', one source' : ''}.
        </p>
      )}
      <HealthLine />
      {focus ? (
        <>
          <p className="glance-lead">First up</p>
          <p className="glance-focus">{focus.title}</p>
          {step && <p className="glance-step">Next step: {step.title}</p>}
          {rest.length > 0 && <ul className="glance-rest">{rest.slice(0, 4).map((task) => <li key={task.id}>{task.title}</li>)}</ul>}
          {rest.length > 4 && <p className="glance-more">and {rest.length - 4} more</p>}
        </>
      ) : <p className="glance-lead">Nothing is waiting. Tell me what you want to get done.</p>}
      {next && <p className="glance-next">Next {missionKind(next.kind)} at {dateLabel(next.scheduled_at)}</p>}
    </div>
  )
}

export function Today({ jarvis }: { jarvis: Jarvis }) {
  return (
    <div className="view">
      <h2>Today</h2>
      <p className="view-note">{jarvis.clock.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
      <AddLine label="task" placeholder="Add a task for today" onAdd={(title) => jarvis.action(() => api.createTask({ title }))} />
      {jarvis.openTasks.length ? <TaskRows tasks={jarvis.openTasks.slice(0, 8)} jarvis={jarvis} /> : <p className="empty">Nothing is waiting. Add a task above, or ask me to.</p>}
      {jarvis.upcoming.length > 0 && (
        <>
          <h3>Coming up</h3>
          <ul className="rows plain">{jarvis.upcoming.slice(0, 3).map((mission) => <li key={mission.id} className="row"><div className="row-body"><span className="row-title static">{mission.title}</span><p className="row-meta"><span>{missionKind(mission.kind)}</span><span>{dateLabel(mission.scheduled_at)}</span><span>{mission.repeat === 'daily' ? 'every day' : 'once'}</span></p></div></li>)}</ul>
        </>
      )}
    </div>
  )
}

export function Tasks({ jarvis }: { jarvis: Jarvis }) {
  const done = jarvis.data.tasks.filter((task) => task.status === 'done')
  const open = jarvis.openTasks.filter((task) => !task.parent_id)
  return (
    <div className="view">
      <h2>Tasks</h2>
      <p className="view-note">{open.length} open, {done.filter((task) => !task.parent_id).length} done</p>
      <AddLine label="task" placeholder="Add a task" onAdd={(title) => jarvis.action(() => api.createTask({ title }))} />
      {jarvis.openTasks.length ? <TaskRows tasks={jarvis.openTasks} jarvis={jarvis} /> : <p className="empty">No open tasks. Add one above, or ask me to.</p>}
      {done.some((task) => !task.parent_id) && <><h3>Done</h3><TaskRows tasks={done.filter((task) => !task.parent_id).slice(0, 20)} jarvis={jarvis} /></>}
    </div>
  )
}

function GoalEditor({ goal, jarvis, close }: { goal: Goal; jarvis: Jarvis; close: () => void }) {
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const title = String(form.get('title') || '').trim()
    if (!title) return
    if (await jarvis.action(() => api.patchGoal(goal.id, {
      title, description: String(form.get('description') || ''), target_date: String(form.get('target_date') || '') || null,
    }))) close()
  }
  function remove() {
    if (window.confirm('Delete goal "' + goal.title + '"? Its tasks stay, without a goal.')) void jarvis.action(() => api.deleteGoal(goal.id)).then(close)
  }
  return (
    <form className="editor" onSubmit={save}>
      <label>Goal<input name="title" defaultValue={goal.title} required maxLength={160} autoFocus /></label>
      <label>What done looks like<textarea name="description" rows={2} defaultValue={goal.description} /></label>
      <label>Target date<input type="date" name="target_date" defaultValue={goal.target_date || ''} /></label>
      <div className="editor-actions"><button type="submit">Save</button><button type="button" onClick={close}>Cancel</button><button type="button" className="danger" onClick={remove}>Delete</button></div>
    </form>
  )
}

export function Goals({ jarvis }: { jarvis: Jarvis }) {
  const [editing, setEditing] = useState<string | null>(null)
  return (
    <div className="view">
      <h2>Goals</h2>
      <p className="view-note">Bigger than a task. Tasks can belong to one.</p>
      <AddLine label="goal" placeholder="Add a goal" onAdd={(title) => jarvis.action(() => api.createGoal({ title }))} />
      {jarvis.data.goals.length === 0 && <p className="empty">No goals yet. Add one above, or tell me what you are working toward.</p>}
      <ul className="rows plain">
        {jarvis.data.goals.map((goal) => {
          const tasks = jarvis.data.tasks.filter((task) => task.goal_id === goal.id)
          const done = tasks.filter((task) => task.status === 'done').length
          const share = tasks.length ? done / tasks.length : 0
          return (
            <li key={goal.id} className={goal.status === 'completed' ? 'row done' : 'row'}>
              <div className="row-body">
                {editing === goal.id ? <GoalEditor goal={goal} jarvis={jarvis} close={() => setEditing(null)} /> : (
                  <>
                    <button className="row-title" onClick={() => setEditing(goal.id)}>{goal.title}</button>
                    {goal.description && <p className="row-text">{goal.description}</p>}
                    <div className="progress" role="img" aria-label={done + ' of ' + tasks.length + ' tasks done'}><span style={{ width: Math.round(share * 100) + '%' }} /></div>
                    <p className="row-meta">
                      <span>{tasks.length ? done + ' of ' + tasks.length + ' tasks done' : 'no tasks yet'}</span>
                      {goal.target_date && <span>target {dateLabel(goal.target_date, false)}</span>}
                      <button onClick={() => void jarvis.action(() => api.patchGoal(goal.id, { status: goal.status === 'completed' ? 'active' : 'completed' }))}>{goal.status === 'completed' ? 'Reopen' : 'Mark complete'}</button>
                    </p>
                  </>
                )}
              </div>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
