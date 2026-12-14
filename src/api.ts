import type { AgentMode, AgentResult, AirField, AppState, Feed, Ledger, HealthLiveReply, HealthView, LiveState, RoomStatus, MetricPoint, MusicStatus, PerceptionState, PlayerEntry, PlayerSearch, PlayerStatus, SatelliteImage, SystemStatus, VoiceStatus, WeatherReport, WeatherSettings } from './types'

declare global {
  interface Window {
    jarvis?: {
      request: <T>(method: string, path: string, body?: unknown) => Promise<T>
      grantMedia: (kind: 'audio' | 'video') => Promise<boolean>
      listCaptureSources: () => Promise<{ id: string; name: string }[]>
      captureSource: (id: string) => Promise<string>
      /** Tell the desktop shell what JARVIS is doing, so the corner eye can show it. */
      presence?: (value: { mood: string; level: number; attention: boolean; look: { x: number; y: number } | null }) => void
      alarm?: (on: boolean) => void
      quit?: () => Promise<void>
      /** Open a public web page in the system browser. */
      openExternal?: (url: string) => Promise<boolean>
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
  weather: () => request<WeatherReport>('GET', '/weather'),
  refreshWeather: () => request<WeatherReport>('POST', '/weather/refresh', {}),
  weatherSettings: () => request<WeatherSettings>('GET', '/weather/settings'),
  saveWeatherSettings: (body: Partial<Omit<WeatherSettings, 'keys'>> & { keys?: Record<string, string> }) => request<WeatherSettings>('POST', '/weather/settings', body),
  airField: () => request<AirField>('GET', '/weather/field'),
  satellite: (layer: 'true_colour' | 'aerosol') => request<SatelliteImage>('GET', '/weather/satellite?layer=' + layer),
  feeds: () => request<Feed[]>('GET', '/feeds'),
  addFeed: (body: { name: string; url: string; page?: string }) => request<Feed>('POST', '/feeds', body),
  removeFeed: (id: string) => request('DELETE', '/feeds/' + id),
  snapshot: (id: string) => request<{ image: string; at: string }>('GET', '/feeds/' + id + '/snapshot'),
  perception: () => request<PerceptionState>('GET', '/perception'),
  perceptionSettings: (body: { enabled?: boolean; camera_index?: number; gestures?: boolean }) => request<PerceptionState>('POST', '/perception/settings', body),
  perceptionToggle: () => request<PerceptionState>('POST', '/perception/toggle', {}),
  perceptionFrame: () => request<{ image: string }>('GET', '/perception/frame'),
  enroll: (seconds = 8) => request<{ ok: boolean; samples: number }>('POST', '/perception/enroll', { seconds }),
  forgetOwner: () => request<PerceptionState>('DELETE', '/perception/owner'),
  calibrate: () => request<PerceptionState>('POST', '/perception/calibrate', {}),
  ackGreeting: (id: string) => request('POST', '/perception/greeting/' + id + '/ack', {}),
  music: () => request<MusicStatus>('GET', '/music'),
  musicSettings: (body: { enabled?: boolean; mode?: 'match' | 'lift' }) => request<MusicStatus>('POST', '/music/settings', body),
  musicControl: (action: string) => request<MusicStatus>('POST', '/music/control', { action }),
  musicFeel: (state: string) => request<MusicStatus>('POST', '/music/feel', { state }),
  musicVibe: (group: string) => request<MusicStatus>('POST', '/music/vibe', { group }),
  musicDevices: () => request<{ id: string; name: string; type: string; active: boolean }[]>('GET', '/music/devices'),
  musicDevice: (id: string) => request<MusicStatus>('POST', '/music/device', { id }),
  musicLogin: () => request<MusicStatus>('POST', '/music/login', {}),
  player: () => request<PlayerStatus>('GET', '/music/player'),
  playerSearch: (q: string) => request<PlayerSearch>('GET', '/music/search?q=' + encodeURIComponent(q)),
  playerPlaylists: () => request<PlayerEntry[]>('GET', '/music/playlists'),
  playerPlay: (uri: string) => request<PlayerStatus>('POST', '/music/play', { uri }),
  playerControl: (action: string, value?: number) => request<PlayerStatus>('POST', '/music/player', value === undefined ? { action } : { action, value }),
  wellbeing: () => request<HealthView>('GET', '/wellbeing'),
  wellbeingLive: () => request<HealthLiveReply>('POST', '/wellbeing/live', {}),
  wellbeingSettings: (body: { checks?: Record<string, boolean>; keep_awake?: boolean; schedule?: { start: string; end: string } | null }) =>
    request<HealthView>('POST', '/wellbeing/settings', body),
  stopAlarm: () => request<HealthView>('POST', '/wellbeing/alarm/stop', {}),
  ackNudge: (id: string) => request('POST', '/wellbeing/nudges/' + id + '/ack', {}),
  fallOk: () => request<HealthView>('POST', '/wellbeing/fall/ok', {}),
  fallRehearse: () => request<{ verdict: 'fallen' | 'fine' | 'unsure'; trail: string[] }>('POST', '/wellbeing/fall/rehearse', {}),
  healthReply: (text: string) => request<{ answered: boolean }>('POST', '/wellbeing/reply', { text }),
  learnPosture: () => request<HealthView>('POST', '/wellbeing/posture/learn', {}),
  measurePulse: () => request<HealthView>('POST', '/wellbeing/pulse', {}),
  exportHealth: () => request<Record<string, unknown>>('GET', '/wellbeing/export'),
  wipeHealth: () => request('DELETE', '/wellbeing/data'),
  room: () => request<RoomStatus>('GET', '/room'),
  roomSettings: (body: { host?: string; username?: string; password?: string; personality?: boolean; quiet?: { start: string; end: string } }) =>
    request<RoomStatus>('POST', '/room/settings', body),
  roomSearch: () => request<{ cameras: { host: string; ready: boolean }[] }>('POST', '/room/search', {}),
  roomTest: () => request<{ ok: boolean; detail: string }>('POST', '/room/test', {}),
  roomWatch: (on: boolean) => request<RoomStatus>('POST', '/room/watch', { on }),
  roomMove: (pan: number, tilt: number, seconds: number) => request('POST', '/room/move', { pan, tilt, seconds }),
  roomGesture: (feeling: string) => request('POST', '/room/gesture', { feeling }),
  roomSaveView: (name: string) => request<RoomStatus>('POST', '/room/views/' + encodeURIComponent(name), {}),
  roomGoView: (name: string) => request<RoomStatus>('POST', '/room/views/' + encodeURIComponent(name) + '/go', {}),
  roomDeleteView: (name: string) => request<RoomStatus>('DELETE', '/room/views/' + encodeURIComponent(name)),
  roomFrame: () => request<{ image: string }>('GET', '/room/frame'),
  transcribe: (audio_base64: string) => request<{ text: string }>('POST', '/transcribe', { audio_base64 }),
  vision: (question: string, image_data_url: string) => request<{ reply: string }>('POST', '/vision', { question, image_data_url }),
}
