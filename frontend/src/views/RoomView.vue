<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  api, deviceKindLabels, fmtTime, formatUptime, roomColumns, statusLabels,
  type Device, type DeviceEvent, type FoundDevice, type Location, type RoomOverview,
} from '../api'

const props = defineProps<{ id: string }>()
const room = ref<RoomOverview | null>(null)
const devices = ref<Device[]>([])
const events = ref<DeviceEvent[]>([])
const error = ref('')
const found = ref<FoundDevice[]>([])
const assigning = ref<number | null>(null)
let timer: number | undefined

const pc = computed(() => devices.value.find((d) => d.kind === 'mtr_pc' && d.details?.uptime_seconds != null)
  ?? devices.value.find((d) => d.kind === 'mtr_pc') ?? null)

/** Am PC angemeldetes Ressourcenkonto, wenn es von den Angaben am Raum abweicht (z. B. von Hand eingetragen) */
const accountDiff = computed(() => {
  const acc = String(pc.value?.details?.mtr_account || '')
  const name = String(pc.value?.details?.mtr_display_name || '')
  if (!room.value || (!acc && !name)) return null
  const differs = (acc && acc.toLowerCase() !== (room.value.resource_email || '').toLowerCase())
    || (name && name !== room.value.resource_name)
  return differs ? { acc, name } : null
})
async function takeAccount() {
  const d = accountDiff.value
  if (!d) return
  const loc = (await api<Location[]>('/api/locations')).find((l) => l.id === Number(props.id))
  if (!loc) return
  await api(`/api/locations/${loc.id}`, { method: 'PUT', body: {
    name: loc.name, kind: loc.kind, parent_id: loc.parent_id, notes: loc.notes,
    credential_profile_id: loc.credential_profile_id,
    resource_name: d.name || loc.resource_name, resource_email: d.acc || loc.resource_email } })
  await load()
}

async function load() {
  try {
    const [all, devs, near] = await Promise.all([api<RoomOverview[]>('/api/overview'), api<Device[]>('/api/devices'),
      api<FoundDevice[]>(`/api/devices/found-near/${props.id}`)])
    found.value = near
    room.value = all.find((r) => r.id === Number(props.id)) ?? null
    devices.value = devs.filter((d) => d.room_id === Number(props.id))
    events.value = pc.value ? await api<DeviceEvent[]>(`/api/devices/${pc.value.id}/events?limit=500`) : []
    error.value = ''
  } catch (e: any) {
    error.value = e.message
  }
}

async function assign(f: FoundDevice) {
  const extra = f.other_rooms.length ? `\n\nAchtung: Wird auch in ${f.other_rooms.join(', ')} gefunden. Bitte am Hostnamen oder Aufkleber prüfen, ob es wirklich in diesem Raum steht.` : ''
  if (!confirm(`${f.device.model || 'Gerät'} „${f.device.hostname || f.device.name}“ diesem Raum zuordnen?${extra}`)) return
  assigning.value = f.device.id
  try {
    await api(`/api/devices/${f.device.id}/assign`, { method: 'POST', body: { room_id: Number(props.id) } })
    await load()
  } catch (e: any) { error.value = e.message } finally { assigning.value = null }
}

const problems = computed(() => (room.value?.status_reason || '').split('; ').filter(Boolean))

/** Meetings aus den Beginn-/Ende-Ereignissen des PCs, neueste zuerst */
const meetings = computed(() => {
  const usage = events.value.filter((e) => e.type === 'usage' && e.key === 'in_meeting')
    .sort((a, b) => a.ts.localeCompare(b.ts))
  const list: { start: string; end: string | null; minutes: number | null }[] = []
  let open: string | null = null
  for (const e of usage) {
    if (e.value === 'on') open = e.ts
    else if (open) {
      list.push({ start: open, end: e.ts, minutes: Math.max(1, Math.round((Date.parse(e.ts) - Date.parse(open)) / 60000)) })
      open = null
    }
  }
  if (open) list.push({ start: open, end: null, minutes: null })
  return list.reverse().slice(0, 15)
})

onMounted(() => { load(); timer = window.setInterval(load, 15000) })
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <p><RouterLink to="/overview">← Übersicht</RouterLink></p>
  <p v-if="error" class="error">{{ error }}</p>
  <template v-if="room">
    <h1 style="margin-bottom: 4px">
      <span class="dot" :class="room.status" />{{ room.name }}
      <span v-if="room.in_meeting" class="tag" style="vertical-align: middle">Meeting läuft</span>
    </h1>
    <p v-if="room.resource_name || room.resource_email" style="margin: 0 0 4px">
      {{ room.resource_name }}<template v-if="room.resource_name && room.resource_email"> · </template>
      <a v-if="room.resource_email" :href="`mailto:${room.resource_email}`">{{ room.resource_email }}</a>
    </p>
    <p v-if="accountDiff" class="notice" style="margin: 4px 0 8px">
      Am Teams-Rooms-PC angemeldet: <strong>{{ accountDiff.name }}</strong>
      <template v-if="accountDiff.name && accountDiff.acc"> · </template>{{ accountDiff.acc }}
      <template v-if="room.resource_name || room.resource_email"> – am Raum ist ein anderes Konto eingetragen.</template>
      <button class="link" style="margin-left: 8px" @click="takeAccount">Übernehmen</button>
    </p>
    <p class="muted">{{ room.path || '–' }} · {{ statusLabels[room.status] }}
      <span v-if="room.pc_uptime_seconds != null"> · PC läuft seit {{ formatUptime(room.pc_uptime_seconds) }}</span>
      <span v-if="room.pc_disk_free_gb != null"> · {{ room.pc_disk_free_gb.toLocaleString('de-DE', { maximumFractionDigits: 1 }) }} GB frei</span>
      · <RouterLink :to="`/devices?room=${room.id}`">Geräte verwalten</RouterLink></p>

    <div v-if="problems.length" class="notice">
      <strong>Probleme</strong>
      <ul style="margin: 4px 0 0"><li v-for="p in problems" :key="p">{{ p }}</li></ul>
    </div>

    <div class="cells">
      <component :is="room.cells[c.key]?.device_id ? 'RouterLink' : 'div'" v-for="c in roomColumns" :key="c.key"
        :to="room.cells[c.key]?.device_id ? `/devices/${room.cells[c.key].device_id}` : undefined"
        class="card" style="color: inherit">
        <div>
          <span v-if="room.cells[c.key]?.state && room.cells[c.key].state !== 'none'" class="dot" :class="room.cells[c.key].state" />
          <strong>{{ c.label }}</strong>
        </div>
        <div class="muted">{{ room.cells[c.key]?.state === 'none' || !room.cells[c.key] ? (c.key === 'airmedia' && found.some((f) => (f.device.model || '').toUpperCase().startsWith('AM-')) ? 'gefunden, noch nicht zugeordnet' : 'nicht vorhanden') : room.cells[c.key].text || '–' }}</div>
      </component>
    </div>

    <template v-if="found.length">
      <h2>Im Netz dieses Raums gefunden, noch ohne Raum</h2>
      <p class="muted" style="margin-top: -6px">Der Teams-Rooms-PC dieses Raums findet diese Crestron-Geräte, sie sind aber
        noch keinem Raum zugeordnet. Geräte, die auch andere Räume finden, stehen unten.</p>
      <table>
        <thead><tr><th>Gerät</th><th>Modell</th><th>IP / MAC</th><th>Auch gefunden in</th><th /></tr></thead>
        <tbody>
          <tr v-for="f in found" :key="f.device.id">
            <td><RouterLink :to="`/devices/${f.device.id}`">{{ f.device.hostname || f.device.name }}</RouterLink>
              <div class="muted">{{ f.device.serial }}</div></td>
            <td>{{ f.device.model || '–' }}</td>
            <td>{{ f.device.ip || '–' }}<div class="muted">{{ f.device.mac }}</div></td>
            <td :class="{ muted: !f.other_rooms.length }">{{ f.other_rooms.length ? f.other_rooms.join(', ') : 'nur hier' }}</td>
            <td style="text-align: right"><button :disabled="assigning === f.device.id" @click="assign(f)">Diesem Raum zuordnen</button></td>
          </tr>
        </tbody>
      </table>
    </template>

    <h2>Geräte</h2>
    <table>
      <thead><tr><th>Gerät</th><th>Typ</th><th>Modell</th><th>IP</th><th>Status</th></tr></thead>
      <tbody>
        <tr v-for="d in devices" :key="d.id">
          <td><RouterLink :to="`/devices/${d.id}`">{{ d.name }}</RouterLink><div class="muted">{{ d.serial }}</div></td>
          <td>{{ deviceKindLabels[d.kind] }}</td>
          <td>{{ d.model || '–' }}</td>
          <td>{{ d.ip || '–' }}</td>
          <td><span class="badge" :class="d.status">{{ statusLabels[d.status] }}</span>
            <div class="muted" v-if="d.status_reason">{{ d.status_reason }}</div></td>
        </tr>
        <tr v-if="!devices.length"><td colspan="5" class="muted">Diesem Raum sind noch keine Geräte zugeordnet.</td></tr>
      </tbody>
    </table>

    <h2>Letzte Meetings</h2>
    <table v-if="pc">
      <thead><tr><th>Beginn</th><th>Ende</th><th>Dauer</th></tr></thead>
      <tbody>
        <tr v-for="m in meetings" :key="m.start">
          <td>{{ fmtTime(m.start) }}</td>
          <td>{{ m.end ? fmtTime(m.end) : 'läuft' }}</td>
          <td>{{ m.minutes == null ? '–' : `${m.minutes} min` }}</td>
        </tr>
        <tr v-if="!meetings.length"><td colspan="3" class="muted">Noch keine Meetings erfasst.</td></tr>
      </tbody>
    </table>
    <p v-else class="muted">Kein Teams-Rooms-PC mit Agent in diesem Raum.</p>
  </template>
  <p v-else-if="!error" class="muted">Lade …</p>
</template>
