// The conversation with JARVIS: sending, live progress while a turn runs, approvals, and a queue
// for anything typed while it is busy. No browser or React in here, so it is tested on its own.

export type Step = { tool: string; arguments: Record<string, unknown>; ok: boolean; summary: string; seconds?: number }
export type Approval = { id: string; tool: string; arguments: Record<string, unknown>; reason: string }
export type TurnResult = {
  status?: string
  reply: string
  steps?: Step[]
  changed?: boolean
  session_id?: string
  client_actions?: { name: string; arguments: Record<string, unknown> }[]
  approval?: Approval | null
}
export type Live = { busy: boolean; text: string; steps: Step[]; phase: string; tool: string | null }
export type Mode = 'ask' | 'plan' | 'careful'

export type Entry = {
  id: number
  asked: string
  reply: string
  steps: Step[]
  approval: Approval | null
  error: string | null
  pending: boolean
}

export type ConversationState = {
  entries: Entry[]
  busy: boolean
  /** True while an approval is waiting for the owner. */
  waiting: boolean
  liveText: string
  liveSteps: Step[]
  phase: string
  tool: string | null
  queued: string[]
}

export type Deps = {
  createSession: () => Promise<string>
  turn: (text: string, session: string, mode: Mode) => Promise<TurnResult>
  live: (session: string) => Promise<Live>
  answer: (approvalId: string, approve: boolean) => Promise<TurnResult>
  /** Run `callback` repeatedly until the returned function is called. */
  every: (callback: () => Promise<void> | void) => () => void
  onResult?: (result: TurnResult) => void
}

const KEEP = 40

export function createConversation(deps: Deps) {
  let state: ConversationState = { entries: [], busy: false, waiting: false, liveText: '', liveSteps: [], phase: 'idle', tool: null, queued: [] }
  let session: string | null = null
  let nextId = 1
  let mode: Mode = 'ask'
  const listeners = new Set<(state: ConversationState) => void>()

  function update(patch: Partial<ConversationState>) {
    state = { ...state, ...patch }
    for (const listener of [...listeners]) listener(state)
  }

  function patchEntry(id: number, patch: Partial<Entry>) {
    update({ entries: state.entries.map((entry) => (entry.id === id ? { ...entry, ...patch } : entry)) })
  }

  function watch(): () => void {
    return deps.every(async () => {
      if (!session) return
      try {
        const live = await deps.live(session)
        if (state.busy) update({ liveText: live.text, liveSteps: live.steps, phase: live.phase, tool: live.tool })
      } catch {
        // Progress is a nicety. The turn itself reports real failures.
      }
    })
  }

  function settle(id: number, result: TurnResult, earlier: Step[] = []) {
    patchEntry(id, {
      reply: result.reply,
      steps: [...earlier, ...(result.steps ?? [])].filter((step, index, all) => all.indexOf(step) === index),
      approval: result.approval ?? null,
      pending: false,
    })
    update({ waiting: Boolean(result.approval) })
    deps.onResult?.(result)
  }

  async function run(text: string) {
    const id = nextId++
    update({
      busy: true, liveText: '', liveSteps: [], phase: 'thinking', tool: null,
      entries: [...state.entries, { id, asked: text, reply: '', steps: [], approval: null, error: null, pending: true }].slice(-KEEP),
    })
    let stop = () => {}
    try {
      if (!session) session = await deps.createSession()
      stop = watch()
      settle(id, await deps.turn(text, session, mode))
    } catch (cause) {
      patchEntry(id, { error: cause instanceof Error ? cause.message : 'The request failed', pending: false })
    } finally {
      stop()
      update({ busy: false, liveText: '', liveSteps: [], phase: 'idle', tool: null })
    }
    const [next, ...rest] = state.queued
    if (next !== undefined) {
      update({ queued: rest })
      await run(next)
    }
  }

  return {
    get: () => state,
    subscribe(listener: (state: ConversationState) => void) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    /** Say something to JARVIS. If a turn is running, the message waits its turn. */
    async send(text: string, withMode: Mode = mode) {
      const asked = text.trim()
      if (!asked) return
      mode = withMode
      if (state.busy) {
        update({ queued: [...state.queued, asked] })
        return
      }
      await run(asked)
    },
    /** Approve or deny the action JARVIS is waiting on. */
    async answer(approve: boolean) {
      const entry = [...state.entries].reverse().find((item) => item.approval)
      if (!entry || !entry.approval || state.busy) return
      const approval = entry.approval
      patchEntry(entry.id, { approval: null, pending: true })
      update({ busy: true, waiting: false, phase: 'thinking' })
      const stop = watch()
      try {
        settle(entry.id, await deps.answer(approval.id, approve), entry.steps)
      } catch (cause) {
        patchEntry(entry.id, { error: cause instanceof Error ? cause.message : 'The request failed', pending: false })
      } finally {
        stop()
        update({ busy: false, liveText: '', liveSteps: [], phase: 'idle', tool: null })
      }
    },
    /** Start a new conversation. */
    reset() {
      session = null
      update({ entries: [], queued: [], waiting: false })
    },
  }
}
