export type Status = 'online' | 'warning' | 'offline' | 'unknown'
export type LocationKind = 'site' | 'building' | 'floor' | 'room'
export type DeviceKind = 'cresnext' | 'samsung_mdc' | 'mtr_pc' | 'ping' | 'manual'

export interface Location {
  id: number; name: string; kind: LocationKind; parent_id: number | null; notes: string
  resource_name: string; resource_email: string; credential_profile_id: number | null
}
export interface FoundDevice {
  device: Device
  last_seen: string
  other_rooms: string[]
}

export interface CredentialProfile {
  id: number; name: string; username: string; has_password: boolean; is_default: boolean; used_by: number
}
export interface SettingValue<T = any> { value: T; source: 'env' | 'web'; env: T }
export type SettingsMap = Record<string, SettingValue>
export interface Device {
  id: number; name: string; kind: DeviceKind; ip: string; room_id: number | null
  model: string; serial: string; mac: string; firmware: string; hostname: string; notes: string
  username: string; has_password: boolean; mdc_id: number; has_agent_token: boolean
  status: Status; status_reason: string; last_seen: string | null; last_check: string | null
  details: Record<string, any>
}
export interface DeviceEvent { id: number; ts: string; type: string; key: string; value: string; data: Record<string, any> }
export interface RoomOverview {
  id: number; name: string; path: string; status: Status; device_count: number; offline_count: number; in_meeting: boolean
  pc_uptime_seconds: number | null; pc_disk_free_gb: number | null
  status_reason: string
  resource_name: string; resource_email: string
  cells: Record<string, RoomCell>
}
export type CellState = Status | 'none'
export interface RoomCell { state: CellState; text: string; device_id: number | null }
/** Spalten der Raumtabelle in Anzeige-Reihenfolge */
export const roomColumns: { key: string; label: string }[] = [
  { key: 'pc', label: 'PC' }, { key: 'touchpanel', label: 'Touchpanel' }, { key: 'airmedia', label: 'AirMedia' },
  { key: 'camera', label: 'Kamera' }, { key: 'microphone', label: 'Mikrofon' }, { key: 'speaker', label: 'Lautsprecher' },
  { key: 'displays', label: 'Displays' },
]
/** Laufzeit lesbar: "3 T 4 h", "5 h 12 min", "8 min" */
export function formatUptime(seconds: number | null | undefined): string {
  if (seconds == null) return '–'
  const d = Math.floor(seconds / 86400), h = Math.floor((seconds % 86400) / 3600), m = Math.floor((seconds % 3600) / 60)
  if (d) return `${d} T ${h} h`
  if (h) return `${h} h ${m} min`
  return `${m} min`
}
export interface User { id: number; username: string }

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message)
  }
}

/** Wandanzeige: Schluessel aus #/wall?key=..., nur lesend, ohne Anmeldung */
export function kioskKey(): string {
  try { return sessionStorage.getItem('kioskKey') || '' } catch { return '' }
}

export async function api<T>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = options.body !== undefined ? { 'Content-Type': 'application/json' } : {}
  if (kioskKey()) headers['X-Kiosk-Key'] = kioskKey()
  const res = await fetch(path, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    credentials: 'same-origin',
  })
  if (res.status === 401 && !path.startsWith('/api/login') && !kioskKey()) {
    window.location.hash = '#/login'
  }
  if (!res.ok) {
    let msg = `Fehler ${res.status}`
    let detail: unknown
    try {
      const data = await res.json()
      detail = data.detail
      if (typeof data.detail === 'string') msg = data.detail
      else if (Array.isArray(data.detail)) msg = data.detail.map((d: any) => d.msg).join(', ')
      else if (data.detail && typeof data.detail === 'object') msg = Object.values(data.detail).join(', ')
    } catch { /* keine JSON-Antwort */ }
    throw new ApiError(res.status, msg, detail)
  }
  return res.json() as Promise<T>
}

export const kindLabels: Record<LocationKind, string> = {
  site: 'Standort', building: 'Gebäude', floor: 'Etage', room: 'Raum',
}
export const deviceKindLabels: Record<DeviceKind, string> = {
  cresnext: 'Crestron (CresNext-API)', samsung_mdc: 'Samsung-Display (MDC)', mtr_pc: 'Teams-Rooms-PC (Agent)',
  ping: 'Nur Ping', manual: 'Nur Inventar',
}
export const statusLabels: Record<Status, string> = {
  online: 'Online', warning: 'Warnung', offline: 'Offline', unknown: 'Unbekannt',
}

export function fmtTime(ts: string | null): string {
  return ts ? new Date(ts).toLocaleString('de-DE') : '–'
}

export function locationPath(id: number | null, all: Location[]): string {
  const byId = new Map(all.map((l) => [l.id, l]))
  const parts: string[] = []
  let cur = id != null ? byId.get(id) : undefined
  while (cur) { parts.unshift(cur.name); cur = cur.parent_id != null ? byId.get(cur.parent_id) : undefined }
  return parts.join(' / ')
}

export interface OpenAlert {
  room_id: number; room_name: string; path: string; problems: string[]
  since: string; raised_at: string; ack_at: string | null; ack_by: string
}
export interface AlertHistory {
  id: number; ts: string; room_id: number | null; room_name: string
  kind: 'raised' | 'changed' | 'resolved' | 'ack'; problems: string[]; user: string
}
export interface AlertsResponse { open: OpenAlert[]; history: AlertHistory[]; teams: boolean }

export interface WallRoom {
  id: number; name: string; path: string; status: Status; in_meeting: boolean
  alarm: 'open' | 'acked' | null; problems: string[]; resource_name: string
}
export interface WallDay { day: string; date: string; meetings: number; meeting_hours: number; alarms: number; future: boolean }
export interface Scope {
  id: number; name: string; kind: string; path: string; label: string; rooms: number; depth: number
}

export interface Wallboard {
  scope: { id: number; name: string; path: string } | null
  now: string; rooms_total: number; rooms_in_meeting: number; rooms_with_alarm: number; alarms_unacked: number
  rooms_with_warning: number; resolved_today: number; resolved_week: number
  availability_week: number | null; mttr_week_minutes: number | null
  meetings_week: number; meeting_hours_week: number; utilization_week: number | null
  work_hours: string
  top_rooms: { id: number; name: string; path: string; meetings: number; meeting_hours: number; utilization: number | null }[]
  days: WallDay[]; rooms: WallRoom[]
}
