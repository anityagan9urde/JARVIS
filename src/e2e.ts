// Hooks for the end-to-end scripts. Loaded only when the app is started by one of them.

import { api } from './api'
import type { View } from './commands'
import { presence, type Mood } from './presence'
import { conversation, dataChanged, layout, showing } from './session'
import { voiceSelfTest } from './voiceSelfTest'

const hooks = {
  voiceSelfTest,
  async seed() {
    const goal = (await api.createGoal({ title: 'Ship the JARVIS interface', description: 'Orb, two layouts, and the corner eye.' })) as { id: string }
    const tomorrow = new Date(Date.now() + 86400000)
    tomorrow.setHours(9, 0, 0, 0)
    await api.createTask({ title: 'Review the phase 2 pull request', priority: 1, goal_id: goal.id, due_at: tomorrow.toISOString() })
    await api.createTask({ title: 'Call the dentist about Thursday' })
    await api.createTask({ title: 'Renew the car insurance before it lapses at the end of the month', priority: 1 })
    await api.createTask({ title: 'Order a PM2.5 sensor for the balcony', goal_id: goal.id })
    await api.createTask({ title: 'Back up the laptop', priority: 3 })
    const trip = (await api.createTask({ title: 'Book flights to Pune' })) as { id: string }
    const compare = (await api.createTask({ title: 'Compare fares for Friday evening', parent_id: trip.id })) as { id: string }
    await api.createTask({ title: 'Ask about the weekend at the office', parent_id: trip.id })
    await api.patchTask(compare.id, { status: 'done' })
    await api.createGoal({ title: 'Run a half marathon' })
    await api.createMission({ title: 'Morning briefing', kind: 'briefing', scheduled_at: tomorrow.toISOString(), repeat: 'daily' })
    dataChanged()
  },
  layout(name: 'flow' | 'engine') { layout.set(name) },
  show(view: View | null) { showing.set(view) },
  presence(mood: Mood, level = 0) { presence.set({ mood, level }) },
  async say(text: string) { await conversation.send(text, 'ask') },
  async answer(approve: boolean) { await conversation.answer(approve) },
  state() { return conversation.get() },
}

;(window as unknown as { __jarvisE2E: typeof hooks; __jarvisVoiceSelfTest: typeof voiceSelfTest }).__jarvisE2E = hooks
;(window as unknown as { __jarvisVoiceSelfTest: typeof voiceSelfTest }).__jarvisVoiceSelfTest = voiceSelfTest
