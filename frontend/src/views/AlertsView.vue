<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { api, fmtTime, type AlertsResponse } from '../api'
import AlertBanner from '../components/AlertBanner.vue'
import ScopeSelect from '../components/ScopeSelect.vue'
import { scope, withScope } from '../scope'

const data = ref<AlertsResponse | null>(null)
const testMsg = ref('')
let timer: number | undefined
const kindLabels: Record<string, string> = { raised: 'Alarm', changed: 'Geändert', resolved: 'Behoben', ack: 'Quittiert' }

async function load() { data.value = await api<AlertsResponse>(withScope('/api/alerts')) }
watch(scope, load)
async function teamsTest() {
  testMsg.value = 'Sende …'
  try {
    await api('/api/alerts/test', { method: 'POST' })
    testMsg.value = 'Testnachricht verschickt, bitte im Teams-Kanal prüfen.'
  } catch (e: any) { testMsg.value = e.message }
}
onMounted(() => { load(); timer = window.setInterval(load, 15000) })
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <div class="page-head"><h1>Alarme</h1><ScopeSelect /></div>
  <AlertBanner />
  <p v-if="data && !data.open.length" class="muted">Keine offenen Alarme.</p>
  <h2>Verlauf</h2>
  <table v-if="data">
    <thead><tr><th>Zeit</th><th>Raum</th><th>Ereignis</th><th>Details</th></tr></thead>
    <tbody>
      <tr v-for="e in data.history" :key="e.id">
        <td class="nowrap">{{ fmtTime(e.ts) }}</td>
        <td><RouterLink v-if="e.room_id" :to="`/room/${e.room_id}`">{{ e.room_name }}</RouterLink><span v-else>{{ e.room_name }}</span></td>
        <td><span class="badge" :class="{ offline: e.kind === 'raised', warning: e.kind === 'changed', online: e.kind === 'resolved', unknown: e.kind === 'ack' }">{{ kindLabels[e.kind] }}</span></td>
        <td>
          <span v-if="e.kind === 'ack'">von {{ e.user }}</span>
          <span v-else>{{ e.problems.join('; ') || '–' }}</span>
        </td>
      </tr>
      <tr v-if="!data.history.length"><td colspan="4" class="muted">Noch keine Alarme.</td></tr>
    </tbody>
  </table>
  <p class="muted" style="margin-top: 12px">
    Ein Alarm entsteht, wenn ein Problem länger als 5 Minuten besteht (ALERT_DELAY).
    <template v-if="data?.teams"> Alarme gehen zusätzlich in den Teams-Kanal:
      <button class="secondary" @click="teamsTest">Testnachricht senden</button> {{ testMsg }}</template>
  </p>
</template>
