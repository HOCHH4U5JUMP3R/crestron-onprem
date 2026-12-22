<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api } from '../api'
import ScopeSelect from '../components/ScopeSelect.vue'
import { scope, withScope } from '../scope'

interface RoomStat { room_id: number; room: string; path: string; availability_percent: number | null; meeting_hours: number }
const days = ref(7)
const rows = ref<RoomStat[]>([])

async function load() {
  rows.value = (await api<{ rooms: RoomStat[] }>(withScope(`/api/analytics?days=${days.value}`))).rooms
    .sort((a, b) => (a.availability_percent ?? 101) - (b.availability_percent ?? 101))
}
watch([days, scope], load)
onMounted(load)
</script>

<template>
  <div class="page-head"><h1>Auswertung</h1><ScopeSelect /></div>
  <div class="toolbar">
    <label>Zeitraum
      <select v-model.number="days">
        <option :value="1">Letzte 24 Stunden</option>
        <option :value="7">Letzte 7 Tage</option>
        <option :value="30">Letzte 30 Tage</option>
        <option :value="90">Letzte 90 Tage</option>
      </select>
    </label>
  </div>
  <p class="muted">Verfügbarkeit = Anteil der Zeit, in der die Geräte des Raums erreichbar waren. Meetingzeit kommt vom Agent auf dem Teams-Rooms-PC.</p>
  <table>
    <thead><tr><th>Raum</th><th>Ort</th><th>Verfügbarkeit</th><th>Meetingzeit</th></tr></thead>
    <tbody>
      <tr v-for="r in rows" :key="r.room_id">
        <td>{{ r.room }}</td>
        <td class="muted">{{ r.path }}</td>
        <td>
          <template v-if="r.availability_percent != null">
            <div style="display: flex; align-items: center; gap: 8px">
              <div style="width: 120px; height: 8px; background: var(--line); border-radius: 4px">
                <div :style="{ width: r.availability_percent + '%', height: '8px', borderRadius: '4px',
                  background: r.availability_percent >= 99 ? 'var(--ok)' : r.availability_percent >= 95 ? 'var(--warn)' : 'var(--bad)' }" />
              </div>
              {{ r.availability_percent.toLocaleString('de-DE') }} %
            </div>
          </template>
          <span v-else class="muted">noch keine Daten</span>
        </td>
        <td>{{ r.meeting_hours.toLocaleString('de-DE') }} h</td>
      </tr>
    </tbody>
  </table>
</template>
