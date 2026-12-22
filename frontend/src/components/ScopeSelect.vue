<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type Scope } from '../api'
import { scope } from '../scope'

/** Auswahl Standort/Gebaeude/Etage; gilt fuer Uebersicht, Alarme und Auswertung gemeinsam. */
const scopes = ref<Scope[]>([])
onMounted(async () => {
  try {
    scopes.value = await api<Scope[]>('/api/scopes')
    if (scope.value != null && !scopes.value.some((s) => s.id === scope.value)) scope.value = null
  } catch { /* ohne Auswahl weiter */ }
})
const indent = (s: Scope) => '\u00a0\u00a0\u00a0'.repeat(s.depth)
</script>

<template>
  <label v-if="scopes.length" class="scope">
    <select v-model="scope" :class="{ active: scope != null }">
      <option :value="null">Alle Standorte</option>
      <option v-for="s in scopes" :key="s.id" :value="s.id">{{ indent(s) }}{{ s.name }} ({{ s.rooms }})</option>
    </select>
  </label>
</template>

<style scoped>
.scope select { min-width: 220px; }
.scope select.active { border-color: var(--accent); background: #e6eefc; font-weight: 600; }
</style>
