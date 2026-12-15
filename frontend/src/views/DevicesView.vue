<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DeviceForm from '../components/DeviceForm.vue'
import { api, deviceKindLabels, fmtTime, locationPath, statusLabels, type Device, type Location } from '../api'

const route = useRoute()
const router = useRouter()
const devices = ref<Device[]>([])
const locations = ref<Location[]>([])
const adding = ref(false)
const error = ref('')
const filter = ref('')
const roomFilter = ref<number | null>(route.query.room ? Number(route.query.room) : null)

async function load() {
  ;[devices.value, locations.value] = await Promise.all([
    api<Device[]>('/api/devices'), api<Location[]>('/api/locations')])
}

const shown = computed(() => {
  const f = filter.value.toLowerCase()
  return devices.value.filter((d) =>
    (roomFilter.value == null || (roomFilter.value === 0 ? d.room_id == null : d.room_id === roomFilter.value)) &&
    (!f || [d.name, d.ip, d.model, d.serial, d.hostname].join(' ').toLowerCase().includes(f)))
})
const rooms = computed(() => locations.value.filter((l) => l.kind === 'room')
  .map((r) => ({ id: r.id, label: locationPath(r.id, locations.value) })).sort((a, b) => a.label.localeCompare(b.label)))

watch(roomFilter, (v) => router.replace({ query: v == null ? {} : { room: String(v) } }))

async function create(body: Record<string, unknown>) {
  error.value = ''
  try {
    const d = await api<Device>('/api/devices', { method: 'POST', body })
    adding.value = false
    router.push(`/devices/${d.id}`)
  } catch (e: any) {
    error.value = e.message
  }
}

onMounted(load)
</script>

<template>
  <h1>Geräte</h1>
  <div class="toolbar">
    <select v-model="roomFilter">
      <option :value="null">Alle Räume</option>
      <option :value="0">Ohne Raum (neu gefunden)</option>
      <option v-for="r in rooms" :key="r.id" :value="r.id">{{ r.label }}</option>
    </select>
    <input v-model="filter" placeholder="Suchen (Name, IP, Seriennummer …)" />
    <button style="margin-left: auto" @click="adding = !adding">{{ adding ? 'Schließen' : 'Gerät hinzufügen' }}</button>
  </div>
  <div v-if="adding" class="card" style="margin-bottom: 16px">
    <p v-if="error" class="error">{{ error }}</p>
    <DeviceForm :locations="locations" :preset-room="roomFilter" @save="create" @cancel="adding = false" />
  </div>
  <table>
    <thead><tr><th>Status</th><th>Name</th><th>Typ</th><th>Raum</th><th>IP</th><th>Modell</th><th>Zuletzt gesehen</th></tr></thead>
    <tbody>
      <tr v-for="d in shown" :key="d.id">
        <td><span class="badge" :class="d.status" :title="d.status_reason">{{ statusLabels[d.status] }}</span></td>
        <td><RouterLink :to="`/devices/${d.id}`">{{ d.name }}</RouterLink>
          <div v-if="d.status_reason" class="muted">{{ d.status_reason }}</div></td>
        <td>{{ deviceKindLabels[d.kind] }}</td>
        <td>{{ locationPath(d.room_id, locations) || '–' }}</td>
        <td>{{ d.ip || '–' }}</td>
        <td>{{ d.model || '–' }}</td>
        <td>{{ fmtTime(d.last_seen) }}</td>
      </tr>
      <tr v-if="!shown.length"><td colspan="7" class="muted">Keine Geräte gefunden.</td></tr>
    </tbody>
  </table>
</template>
