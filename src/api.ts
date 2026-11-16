import type { AgentMode, AgentResult, AppState, Ledger, LiveState, MetricPoint, SystemStatus, VoiceStatus } from './types'

declare global {
  interface Window {
    jarvis?: {
      request: <T>(method: string, path: string, body?: unknown) => Promise<T>
      grantMedia: (kind: 'audio' | 'video') => Promise<boolean>
      listCaptureSources: () => Promise<{ id: string; name: string }[]>
      captureSource: (id: string) => Promise<string>
      /** Tell the desktop shell what JARVIS is doing, so the corner eye can show it. */
      presence?: (value: { mood: string; level: number; attention: boolean }) => void
      e2e?: boolean
    }
  }
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (!window.jarvis) throw new Error('Open JARVIS in the desktop app to use local data.')
  return window.jarvis.request<T>(method, path, body)
}

export const api = {
  state: () => request<AppState>('GET', '/state'),
  system: () => request<SystemStatus>('GET', '/system'),
  ledger: () => request<Ledger>('GET', '/ledger'),
  metric: (name: string, limit = 60) => request<MetricPoint[]>('GET', '/metrics/' + name + '?limit=' + limit),
  voice: () => request<VoiceStatus>('GET', '/voice'),
  prepareVoice: () => request<{ models: Record<string, string> }>('POST', '/voice/prepare', {}),
  createGoal: (body: unknown) => request('POST', '/goals', body),
  patchGoal: (id: string, body: unknown) => request('PATCH', '/goals/' + id, body),
  deleteGoal: (id: string) => request('DELETE', '/goals/' + id),
  createTask: (body: unknown) => request('POST', '/tasks', body),
  patchTask: (id: string, body: unknown) => request('PATCH', '/tasks/' + id, body),
  deleteTask: (id: string) => request('DELETE', '/tasks/' + id),
  createMission: (body: unknown) => request('POST', '/missions', body),
  runMission: (id: string) => request('POST', '/missions/' + id + '/run'),
  deleteMission: (id: string) => request('DELETE', '/missions/' + id),
  createSession: () => request<{ id: string }>('POST', '/agent/sessions', {}),
  turn: (text: string, session_id: string, mode: AgentMode) => request<AgentResult>('POST', '/agent/turn', { text, session_id, mode }),
  live: (session_id: string) => request<LiveState>('GET', '/agent/sessions/' + session_id + '/live'),
  answerApproval: (id: string, approve: boolean) => request<AgentResult>('POST', '/agent/approvals/' + id, { approve }),
  transcribe: (audio_base64: string) => request<{ text: string }>('POST', '/transcribe', { audio_base64 }),
  vision: (question: string, image_data_url: string) => request<{ reply: string }>('POST', '/vision', { question, image_data_url }),
}
