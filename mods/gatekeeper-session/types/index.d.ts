export type Usage = { utilization: number | null; resetsAt: string | null } | null
export type SessionRow = {
  sessionId: string
  name: string
  project: string
  goal: string
  currentPhase: string
  status: string
  activity: string
  outcome: string
  pending: number
  auto: { enabled: boolean; floor: string } | null
}
export type Home = {
  usage: { fiveHour: Usage; sevenDay: Usage }
  governorEnabled: boolean
  waitingReset: boolean
  sessions: SessionRow[]
  collisions: { file: string; sessions: string[]; names: string[] }[]
}
export type SettingRow = {
  key: string
  kind: string
  value: string
  choices: string[]
  ladder: string[]
  description: string
  groupLabel: string
  needsRestart: boolean
  writable: boolean
}
export type Why = { id: string; reason: string; tier: string }

declare module 'claude-code' {
  interface PluginState {
    'gatekeeper-session': {
      home: Home | null
      settings: SettingRow[] | null
      tab: 'home' | 'settings'
      note: string
      problem: string
      bandHidden: boolean
      why: Why | null
    }
  }
}
