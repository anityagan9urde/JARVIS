export type Goal = {
  id: string
  title: string
  description: string
  status: 'active' | 'completed' | 'paused'
  target_date: string | null
  created_at: string
  updated_at: string
}

export type Task = {
  id: string
  goal_id: string | null
  parent_id: string | null
  title: string
  notes: string
  status: 'open' | 'done'
  priority: number
  due_at: string | null
  created_at: string
  updated_at: string
}

export type Mission = {
  id: string
  title: string
  kind: 'briefing' | 'task_review' | 'codex'
  scheduled_at: string
  repeat: 'none' | 'daily'
  status: 'scheduled' | 'completed'
  last_run_at: string | null
  workspace: string | null
  instructions: string | null
  access: 'read-only' | 'workspace-write'
  resume_latest: number
}

export type Run = {
  id: string
  mission_id: string
  status: 'running' | 'completed' | 'failed'
  started_at: string
  finished_at: string | null
  output: string
  error: string | null
}

export type Event = {
  id: string
  kind: string
  summary: string
  created_at: string
}

export type AppState = {
  goals: Goal[]
  tasks: Task[]
  missions: Mission[]
  runs: Run[]
  events: Event[]
}

export type AgentMode = 'ask' | 'plan' | 'careful'

export type AgentStep = { tool: string; arguments: Record<string, unknown>; ok: boolean; summary: string; seconds: number }

export type AgentResult = {
  reply: string
  changed: boolean
  status?: 'done' | 'needs_approval' | 'stopped'
  session_id?: string
  steps?: AgentStep[]
  client_actions?: { name: string; arguments: Record<string, unknown> }[]
  approval?: { id: string; tool: string; arguments: Record<string, unknown>; reason: string } | null
}

export type SystemStatus = {
  ollama: 'online' | 'offline'
  model: string
  model_installed: boolean
  codex_available: boolean
}


export type LiveState = { busy: boolean; text: string; steps: AgentStep[]; phase: string; tool: string | null }

export type Ledger = {
  sample: {
    ts: string
    gpu: { name: string; vram_total_mb: number; vram_used_mb: number; util: number; temp_c: number | null; power_w: number | null } | null
    cpu_percent: number
    ram_used_mb: number
    ram_total_mb: number
    disk_free_gb: number
    worker_cpu_percent: number
    worker_rss_mb: number
  }
  budget: { vram_mb: Record<string, number>; cpu_percent_avg: number }
}

export type MetricPoint = { ts: string; value: number; tags: Record<string, string> }

export type VoiceStatus = {
  speech: { device: string | null; model: string; loaded: boolean }
  models: Record<string, string>
}

export type AirGroup = { controller: string; pm25: number; sources: { source: string; label: string; pm25: number; distance_km: number | null; note: string }[] }

export type Air = {
  pm25: number | null
  india_aqi: number | null
  us_aqi: number | null
  band: string | null
  spread: [number, number] | null
  agreement: 'agree' | 'disagree' | 'single' | 'none'
  groups: AirGroup[]
  flags: { source: string; kind: string; detail: string }[]
  used: number
  stale: { source: string; label: string; pm25: number; at: string }[]
}

export type WeatherHour = { at: string; temperature: number; rain_chance: number; rain_mm: number; humidity: number; wind: number; pm25: number | null }

export type WeatherReport = {
  at: string | null
  place: string
  air: Air
  air_at: string | null
  air_is_old: boolean
  weather: {
    at: string
    now: { temperature: number; feels_like: number; humidity: number; rain_mm: number; code: number; cloud: number; wind: number; wind_from: number; gusts: number; visibility_m: number }
    hours: WeatherHour[]
  } | null
  weather_is_old: boolean
  sources: Record<string, { status: string; count?: number; detail?: string }>
  alerts: { id: string; created_at: string; kind: string; text: string }[]
  age_minutes: number | null
}

export type WeatherSettings = { name: string; lat: number; lon: number; own_sensor: string; keys: Record<string, boolean> }

export type AirField = { rows: number; cols: number; bbox: number[]; u: number[]; v: number[]; pm25: (number | null)[]; at: string }

export type SatelliteImage = { layer: string; date: string; bbox: number[]; source: string; image: string }

export type Feed = { id: string; name: string; url: string; page: string | null; host: string; added: string }

export type PerceptionState = {
  running: boolean
  paused: boolean
  camera: string
  face: boolean
  faces: number
  owner: boolean | null
  someone_else: boolean
  look: { x: number; y: number } | null
  quality: { ok: boolean; issue: string | null; dim?: boolean } | null
  mood: { state: string; label: string; reason: string; held_s: number; valence: number; arousal: number } | null
  calibration: number | null
  enrolled: boolean
  enrolling: boolean
  greeting: { id: string; text: string; at: number; away_seconds: number | null } | null
  crashes: number
  home: string
  cpu_percent: number | null
  gestures_available: boolean | null
  armed: boolean
  last_gesture: { kind: string; at: number } | null
  settings: { enabled: boolean; camera_index: number | null; gestures: boolean }
}

export type MusicStatus = {
  enabled: boolean
  running: boolean
  logged_in: boolean
  login: { state: string; detail: string }
  now: { title: string; artist: string; group: string; reason: string; uri: string } | null
  playing: boolean
  mode: 'match' | 'lift' | null
  message: string
  kind: string
  auto: boolean
  groups: Record<string, number>
}

export type HealthCheck = {
  name: string
  title: string
  about: string
  on: boolean
  experimental: boolean
  today: Record<string, number | string | boolean | null>
}

export type HealthDay = {
  day: string
  sitting_minutes: number
  first_seen: string | null
  last_seen: string | null
  nudges: number
  alarms: number
  pulse: number | null
  blink_rate: number | null
}

export type HealthView = {
  present: boolean
  armed: boolean
  keep_awake: boolean
  schedule: { start: string; end: string } | null
  alarm: { id: string; reason: string; text: string; since: number } | null
  fall: { id: string; stage: 'confirming' | 'asking' | 'alarm'; question?: string; ask_id?: string; until?: number; detail: string; source?: 'desk' | 'room'; trail?: string[]; seen?: boolean } | null
  cameras?: { desk_covered: boolean; room_covered: boolean }
  nudges: { id: string; check: string; text: string; at: number }[]
  pulse: { bpm: number; quality: number; at: number } | null
  pulse_note: string
  checks: HealthCheck[]
  watching: { running: boolean; paused: boolean; measuring: boolean }
  trends: HealthDay[]
  events: { check: string; kind: string; text: string; at: number }[]
  live?: HealthLive
  averages?: HealthAverages
}

export type HealthLive = {
  fresh: boolean
  readable: boolean
  heart: { bpm: number | null; quality: number; live: boolean; settling: boolean; history: [number, number][] }
  mood: { state: string; label: string; reason: string; since_s: number } | null
  body: { state: 'sitting' | 'standing' | 'away' | string; since_s: number }
  posture: { upright: number; word: string } | null
  eyes: { blink_rate: number; closed_s: number; perclos: number } | null
  attention: number | null
  tension: string | null
}

export type HealthAverages = {
  minutes: number
  heart_rate: number | null
  blink_rate: number | null
  attention: number | null
  tension: string | null
  posture_upright: number | null
  moods: Record<string, number>
  body: Record<string, number>
}

export type HealthLiveReply = {
  live: HealthLive
  averages: HealthAverages
  watching: { running: boolean; paused: boolean; measuring: boolean }
}

export type RoomStatus = {
  configured: boolean
  host: string | null
  username: string
  has_password: boolean
  password_warning: string | null
  quality: 'low' | 'high'
  personality: boolean
  locked: boolean
  quiet: { start: string; end: string } | null
  quiet_now: boolean
  views: string[]
  looking_at: string
  last_action: string
  moves_left: number
  watching: { running: boolean; paused: boolean; camera: string; face: boolean }
  notes: { at: string; view: string; text: string }[]
}

export type PlayerEntry = { uri: string; title: string; detail: string; art: string | null }

export type PlayerNow = {
  title: string
  artist: string
  album: string
  uri: string | null
  art: string | null
  playing: boolean
  progress_ms: number
  duration_ms: number
  shuffle: boolean
  volume: number | null
  device: string | null
  context: string | null
}

export type PlayerStatus = {
  logged_in: boolean
  login: { state: string; detail: string }
  now: PlayerNow | null
  problem: string
  mood: {
    enabled: boolean
    running: boolean
    choosing: boolean
    pick: { title: string; artist: string; group: string; reason: string; uri: string } | null
    mode: 'match' | 'lift' | null
    message: string
    kind: string
  }
}

export type PlayerSearch = { tracks: PlayerEntry[]; playlists: PlayerEntry[]; albums: PlayerEntry[]; artists: PlayerEntry[] }
