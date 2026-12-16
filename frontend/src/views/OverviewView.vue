<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, formatUptime, statusLabels, type RoomOverview } from '../api'

const rooms = ref<RoomOverview[]>([])
const filter = ref('')
const error = ref('')
let timer: number | undefined

async function load() {
  try {
    rooms.value = await api<RoomOverview[]>('/api/overview')
    error.value = ''
  } catch (e: any) {
    error.value = e.message
  }
}

const counts = computed(() => {
  const c = { online: 0, warning: 0, offline: 0, unknown: 0 }
  rooms.value.forEach((r) => c[r.status]++)
  return c
})
const shown = computed(() => {
  const order = { offline: 0, warning: 1, unknown: 2, online: 3 }
  const f = filter.value.toLowerCase()
  return rooms.value
    .filter((r) => !f || `${r.path} ${r.name}`.toLowerCase().includes(f))
    .sort((a, b) => order[a.status] - order[b.status] || a.name.localeCompare(b.name))
})

onMounted(() => { load(); timer = window.setInterval(load, 15000) })
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <h1>Übersicht</h1>
  <p v-if="error" class="error">{{ error }}</p>
  <div class="toolbar">
    <span v-for="(n, s) in counts" :key="s"><span class="dot" :class="s" />{{ statusLabels[s] }}: {{ n }}</span>
    <input v-model="filter" placeholder="Raum suchen" style="margin-left: auto" />
  </div>
  <p v-if="!rooms.length" class="muted">Noch keine Räume angelegt. Lege sie unter „Räume“ an.</p>
  <div class="grid">
    <RouterLink v-for="r in shown" :key="r.id" :to="`/devices?room=${r.id}`" class="card" style="color: inherit">
      <div><span class="dot" :class="r.status" /><strong>{{ r.name }}</strong></div>
      <div class="muted">{{ r.path || '–' }}</div>
      <div class="muted" style="margin-top: 6px">
        {{ r.device_count }} Geräte<span v-if="r.offline_count">, {{ r.offline_count }} offline</span>
        <span v-if="r.in_meeting"> · Meeting läuft</span>
      </div>
      <div class="muted" v-if="r.pc_uptime_seconds != null">
        PC läuft seit {{ formatUptime(r.pc_uptime_seconds) }}
        <span v-if="r.pc_disk_free_gb != null"> · {{ r.pc_disk_free_gb.toLocaleString('de-DE', { maximumFractionDigits: 1 }) }} GB frei</span>
      </div>
    </RouterLink>
  </div>
</template>
