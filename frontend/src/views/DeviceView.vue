<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import DeviceForm from '../components/DeviceForm.vue'
import { api, deviceKindLabels, fmtTime, formatUptime, locationPath, statusLabels, type Device, type DeviceEvent, type Location } from '../api'

const props = defineProps<{ id: string }>()
const router = useRouter()
const device = ref<Device | null>(null)
const events = ref<DeviceEvent[]>([])
const locations = ref<Location[]>([])
const editing = ref(false)
const checking = ref(false)
const token = ref('')
const error = ref('')

async function load() {
  ;[device.value, events.value, locations.value] = await Promise.all([
    api<Device>(`/api/devices/${props.id}`), api<DeviceEvent[]>(`/api/devices/${props.id}/events`),
    api<Location[]>('/api/locations')])
}

async function save(body: Record<string, unknown>) {
  error.value = ''
  try {
    device.value = await api<Device>(`/api/devices/${props.id}`, { method: 'PUT', body })
    editing.value = false
  } catch (e: any) {
    error.value = e.message
  }
}

async function checkNow() {
  checking.value = true
  try {
    device.value = await api<Device>(`/api/devices/${props.id}/check`, { method: 'POST' })
    events.value = await api<DeviceEvent[]>(`/api/devices/${props.id}/events`)
  } finally {
    checking.value = false
  }
}

async function newToken() {
  if (device.value?.has_agent_token && !confirm('Neuen Schlüssel erzeugen? Der alte funktioniert danach nicht mehr.')) return
  token.value = (await api<{ token: string }>(`/api/devices/${props.id}/agent-token`, { method: 'POST' })).token
  await load()
}

async function remove() {
  if (!confirm('Gerät mit allen Ereignissen löschen?')) return
  await api(`/api/devices/${props.id}`, { method: 'DELETE' })
  router.push('/devices')
}

function eventText(e: DeviceEvent) {
  if (e.type === 'status') return `Status: ${statusLabels[e.value as keyof typeof statusLabels] ?? e.value}${e.data?.reason ? ' – ' + e.data.reason : ''}`
  if (e.type === 'usage' && e.key === 'in_meeting') return e.value === 'on' ? 'Meeting beginnt' : 'Meeting endet'
  if (e.type === 'inventory') return `${e.key} geändert: ${e.data?.previous ?? '–'} → ${e.value}`
  return `${e.type} ${e.key} ${e.value}`
}

onMounted(load)
</script>

<template>
  <p><RouterLink to="/devices">← Alle Geräte</RouterLink></p>
  <template v-if="device">
    <h1><span class="badge" :class="device.status">{{ statusLabels[device.status] }}</span> {{ device.name }}</h1>
    <p v-if="device.status_reason" class="notice">{{ device.status_reason }}</p>
    <div class="toolbar">
      <button v-if="device.kind !== 'manual'" :disabled="checking" @click="checkNow">{{ checking ? 'Frage ab …' : 'Jetzt abfragen' }}</button>
      <button class="secondary" @click="editing = !editing">{{ editing ? 'Bearbeiten schließen' : 'Bearbeiten' }}</button>
      <button class="danger" @click="remove">Löschen</button>
    </div>
    <div v-if="editing" class="card" style="margin-bottom: 16px">
      <p v-if="error" class="error">{{ error }}</p>
      <DeviceForm :device="device" :locations="locations" @save="save" @cancel="editing = false" />
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: start">
      <table>
        <tbody>
          <tr><th>Typ</th><td>{{ deviceKindLabels[device.kind] }}</td></tr>
          <tr><th>Raum</th><td>{{ locationPath(device.room_id, locations) || '–' }}</td></tr>
          <tr><th>IP</th><td>{{ device.ip || '–' }}</td></tr>
          <tr><th>Modell</th><td>{{ device.model || '–' }}</td></tr>
          <tr><th>Seriennummer</th><td>{{ device.serial || '–' }}</td></tr>
          <tr><th>MAC</th><td>{{ device.mac || '–' }}</td></tr>
          <tr><th>Firmware / OS</th><td>{{ device.firmware || '–' }}</td></tr>
          <tr><th>Hostname</th><td>{{ device.hostname || '–' }}</td></tr>
          <tr><th>Zuletzt gesehen</th><td>{{ fmtTime(device.last_seen) }}</td></tr>
          <tr><th>Zuletzt geprüft</th><td>{{ fmtTime(device.last_check) }}</td></tr>
          <tr v-if="device.notes"><th>Notizen</th><td>{{ device.notes }}</td></tr>
        </tbody>
      </table>

      <div>
        <div v-if="device.kind === 'mtr_pc'" class="card" style="margin-bottom: 16px">
          <strong>Agent</strong>
          <p class="muted">{{ device.has_agent_token ? 'Schlüssel ist eingerichtet.' : 'Noch kein Schlüssel eingerichtet.' }}</p>
          <div v-if="token" class="notice">
            Neuer Schlüssel (wird nur jetzt angezeigt):<br /><code>{{ token }}</code>
          </div>
          <button class="secondary" @click="newToken">Agent-Schlüssel erzeugen</button>
          <template v-if="device.details?.peripherals?.length">
            <p><strong>USB-Peripherie</strong></p>
            <ul>
              <li v-for="p in device.details.peripherals" :key="p.instance_id || p.name">
                {{ p.name }} <span class="muted">{{ p.status }}</span>
              </li>
            </ul>
          </template>
          <template v-if="device.details?.displays">
            <p><strong>Displays über HDMI</strong>
              <span class="muted" v-if="device.details.expected_displays"> (erwartet: {{ device.details.expected_displays }})</span></p>
            <ul>
              <li v-for="(d, i) in device.details.displays" :key="d.serial || i">
                {{ d.manufacturer }} {{ d.model }} <span class="muted">SN {{ d.serial || '–' }} · {{ d.connection || '?' }}{{ d.active === false ? ' · inaktiv' : '' }}</span>
              </li>
              <li v-if="!device.details.displays.length" class="muted">Kein Display erkannt.</li>
            </ul>
          </template>
          <p v-if="device.details?.call_state">Teams-Status: {{ ({ InACall: 'im Meeting', PostCall: 'Meeting beendet', Idle: 'bereit' } as Record<string, string>)[device.details.call_state] || device.details.call_state }}</p>
          <template v-if="device.details?.mtr_hardware">
            <p><strong>Hardware laut Teams Rooms</strong>
              <span class="muted" v-if="device.details.mtr_hardware_at"> (Stand {{ fmtTime(device.details.mtr_hardware_at) }})</span></p>
            <ul>
              <li v-for="(v, k) in device.details.mtr_hardware" :key="k">
                <span class="dot" :class="v === 'Healthy' ? 'online' : v === 'Unhealthy' ? 'warning' : 'unknown'" />{{ k }}
                <span class="muted">{{ v === 'Healthy' ? 'ok' : v === 'Unhealthy' ? 'nicht verfügbar' : 'nicht genutzt' }}</span>
              </li>
            </ul>
          </template>
          <p v-if="device.details?.uptime_seconds != null">Läuft seit {{ formatUptime(device.details.uptime_seconds) }}
            <span v-if="device.details.pending_reboot" class="muted"> · Neustart ausstehend</span></p>
          <p v-if="device.details?.disk_free_gb != null">Freier Speicher: {{ Number(device.details.disk_free_gb).toLocaleString('de-DE', { maximumFractionDigits: 1 }) }} GB</p>
          <p class="muted" v-if="device.details?.mtr_app_version">Teams-Rooms-App {{ device.details.mtr_app_version }}</p>
        </div>
        <div v-if="device.kind === 'samsung_mdc' && device.details" class="card" style="margin-bottom: 16px">
          <strong>Display</strong>
          <p>Eingeschaltet: {{ device.details.power_on == null ? '–' : device.details.power_on ? 'ja' : 'nein' }}</p>
          <p>Temperatur: {{ device.details.temperature_c ?? '–' }} °C</p>
        </div>
        <h2 style="margin-top: 0">Verlauf</h2>
        <table>
          <tbody>
            <tr v-for="e in events" :key="e.id"><td class="muted" style="white-space: nowrap">{{ fmtTime(e.ts) }}</td><td>{{ eventText(e) }}</td></tr>
            <tr v-if="!events.length"><td class="muted">Noch keine Ereignisse.</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </template>
</template>
