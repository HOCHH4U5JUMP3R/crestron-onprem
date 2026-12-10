<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'

interface Row { id: number | null; name: string; kind: string; room: string; path: string; model: string; serial: string; mac: string; firmware: string; hostname: string; ip: string }
const rows = ref<Row[]>([])
const filter = ref('')
const cols: [keyof Row, string][] = [['path', 'Ort'], ['room', 'Raum'], ['name', 'Name'], ['model', 'Modell'],
  ['serial', 'Seriennummer'], ['mac', 'MAC'], ['firmware', 'Firmware'], ['hostname', 'Hostname'], ['ip', 'IP']]

const shown = computed(() => {
  const f = filter.value.toLowerCase()
  return rows.value.filter((r) => !f || Object.values(r).join(' ').toLowerCase().includes(f))
})

function exportCsv() {
  const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = [cols.map((c) => esc(c[1])).join(';'), ...shown.value.map((r) => cols.map((c) => esc(r[c[0]])).join(';'))]
  const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `inventar-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
}

onMounted(async () => { rows.value = await api<Row[]>('/api/inventory') })
</script>

<template>
  <h1>Inventar</h1>
  <div class="toolbar">
    <input v-model="filter" placeholder="Suchen" />
    <span class="muted">{{ shown.length }} Einträge</span>
    <button style="margin-left: auto" class="secondary" @click="exportCsv">Als CSV für Excel exportieren</button>
  </div>
  <table>
    <thead><tr><th v-for="c in cols" :key="c[0]">{{ c[1] }}</th></tr></thead>
    <tbody>
      <tr v-for="(r, i) in shown" :key="i">
        <td v-for="c in cols" :key="c[0]">
          <RouterLink v-if="c[0] === 'name' && r.id" :to="`/devices/${r.id}`">{{ r.name }}</RouterLink>
          <span v-else>{{ r[c[0]] || '–' }}</span>
        </td>
      </tr>
    </tbody>
  </table>
</template>
