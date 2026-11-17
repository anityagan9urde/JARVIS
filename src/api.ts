import type { AgentMode, AgentResult, AppState, SystemStatus } from './types'

declare global {
  interface Window {
    jarvis?: {
      request: <T>(method: string, path: string, body?: unknown) => Promise<T>
      grantMedia: (kind: 'audio' | 'video') => Promise<boolean>
      listCaptureSources: () => Promise<{ id: string; name: string }[]>
      captureSource: (id: string) => Promise<string>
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
  createGoal: (body: unknown) => request('POST', '/goals', body),
  patchGoal: (id: string, body: unknown) => request('PATCH', '/goals/' + id, body),
  deleteGoal: (id: string) => request('DELETE', '/goals/' + id),
  createTask: (body: unknown) => request('POST', '/tasks', body),
  patchTask: (id: string, body: unknown) => request('PATCH', '/tasks/' + id, body),
  deleteTask: (id: string) => request('DELETE', '/tasks/' + id),
  createMission: (body: unknown) => request('POST', '/missions', body),
  runMission: (id: string) => request('POST', '/missions/' + id + '/run'),
  deleteMission: (id: string) => request('DELETE', '/missions/' + id),
  command: (text: string, session_id?: string, mode: AgentMode = 'ask') => request<AgentResult>('POST', '/command', { text, session_id, mode }),
  answerApproval: (id: string, approve: boolean) => request<AgentResult>('POST', '/agent/approvals/' + id, { approve }),
  transcribe: (audio_base64: string) => request<{ text: string }>('POST', '/transcribe', { audio_base64 }),
  vision: (question: string, image_data_url: string) => request<{ reply: string }>('POST', '/vision', { question, image_data_url }),
}

