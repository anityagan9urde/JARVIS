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
