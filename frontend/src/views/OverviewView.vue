<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, formatUptime, roomColumns, statusLabels, type RoomOverview } from '../api'
import AlertBanner from '../components/AlertBanner.vue'
import ScopeSelect from '../components/ScopeSelect.vue'
import { scope, withScope } from '../scope'

const props = defineProps<{ wall?: boolean }>()

const router = useRouter()
const rooms = ref<RoomOverview[]>([])
const filter = ref('')
const onlyProblems = ref(false)
const error = ref('')
let timer: number | undefined

async function load() {
  try {
    rooms.value = await api<RoomOverview[]>(withScope('/api/overview'))
    error.value = ''
  } catch (e: any) {
    error.value = e.message
  }
}

watch(scope, load)

const counts = computed(() => {
  const c = { online: 0, warning: 0, offline: 0, unknown: 0 }
  rooms.value.forEach((r) => c[r.status]++)
  return c
})
const meetings = computed(() => rooms.value.filter((r) => r.in_meeting).length)
const shown = computed(() => {
  const order = { offline: 0, warning: 1, unknown: 2, online: 3 }
  const f = filter.value.toLowerCase()
  return rooms.value
    .filter((r) => !f || `${r.path} ${r.name} ${r.resource_name} ${r.resource_email}`.toLowerCase().includes(f))
    .filter((r) => !onlyProblems.value || r.status === 'offline' || r.status === 'warning')
    .sort((a, b) => order[a.status] - order[b.status] || a.path.localeCompare(b.path) || a.name.localeCompare(b.name))
})

function gb(v: number | null) {
  return v == null ? '–' : `${v.toLocaleString('de-DE', { maximumFractionDigits: 0 })} GB`
}

onMounted(() => { load(); timer = window.setInterval(load, 15000) })
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <div v-if="!props.wall" class="page-head"><h1>Übersicht</h1><ScopeSelect /></div>
  <AlertBanner v-if="!props.wall" />
  <p v-if="error" class="error">{{ error }}</p>
  <div class="toolbar">
    <span v-for="(n, s) in counts" :key="s" class="pill"><span class="dot" :class="s" />{{ statusLabels[s] }}: {{ n }}</span>
    <span class="pill"><span class="dot meeting" />Im Meeting: {{ meetings }}</span>
    <label v-if="!props.wall" class="inline" style="margin-left: auto"><input type="checkbox" v-model="onlyProblems" /> nur Räume mit Problemen</label>
    <input v-if="!props.wall" v-model="filter" placeholder="Raum suchen" />
  </div>
  <p v-if="!rooms.length" class="muted">Noch keine Räume angelegt. Lege sie unter „Räume“ an.</p>
  <table v-else class="rooms">
    <thead>
      <tr>
        <th>Raum</th><th>Meeting</th>
        <th v-for="c in roomColumns" :key="c.key" class="cell">{{ c.label }}</th>
        <th>Laufzeit</th><th>Frei</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="r in shown" :key="r.id" :class="{ clickable: !props.wall }" @click="!props.wall && router.push(`/room/${r.id}`)">
        <td>
          <span class="dot" :class="r.status" /><strong>{{ r.name }}</strong>
          <div class="muted">{{ r.path || '–' }}<template v-if="r.resource_name"> · {{ r.resource_name }}</template></div>
          <div v-if="r.status_reason && r.status !== 'online'" class="reason">{{ r.status_reason }}</div>
        </td>
        <td><span v-if="r.in_meeting" class="tag">läuft</span><span v-else class="muted">–</span></td>
        <td v-for="c in roomColumns" :key="c.key" class="cell" :title="r.cells[c.key]?.text">
          <span v-if="!r.cells[c.key] || r.cells[c.key].state === 'none'" class="muted">–</span>
          <span v-else class="dot big" :class="r.cells[c.key].state" />
        </td>
        <td class="nowrap">{{ r.pc_uptime_seconds == null ? '–' : formatUptime(r.pc_uptime_seconds) }}</td>
        <td class="nowrap" :class="{ warn: r.pc_disk_free_gb != null && r.pc_disk_free_gb < 10 }">{{ gb(r.pc_disk_free_gb) }}</td>
      </tr>
    </tbody>
  </table>
  <p v-if="!props.wall" class="muted" style="margin-top: 8px">Grün = ok, gelb = Warnung, rot = offline, grau = unbekannt, – = im Raum nicht vorhanden.
    Mit der Maus über einem Punkt steht der Grund. Klick auf einen Raum öffnet die Raumseite.</p>
</template>
