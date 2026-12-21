<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, type AlertsResponse } from './api'

const route = useRoute()
const router = useRouter()
const showNav = computed(() => !route.meta.public)

// Zahl der unquittierten Alarme im Menue
const alarmCount = ref(0)
let timer: number | undefined
async function loadAlarms() {
  if (!showNav.value) return
  try {
    const r = await api<AlertsResponse>('/api/alerts')
    alarmCount.value = r.open.filter((a) => !a.ack_at).length
  } catch { /* nicht angemeldet */ }
}
onMounted(() => { loadAlarms(); timer = window.setInterval(loadAlarms, 30000) })
watch(() => route.fullPath, loadAlarms)
onUnmounted(() => window.clearInterval(timer))

async function logout() {
  await api('/api/logout', { method: 'POST' })
  router.push('/login')
}
</script>

<template>
  <header v-if="showNav" class="topbar">
    <strong class="brand">Crestron On-Premise</strong>
    <nav>
      <RouterLink to="/overview">Übersicht</RouterLink>
      <RouterLink to="/alerts">Alarme<span v-if="alarmCount" class="count">{{ alarmCount }}</span></RouterLink>
      <RouterLink to="/rooms">Räume</RouterLink>
      <RouterLink to="/devices">Geräte</RouterLink>
      <RouterLink to="/inventory">Inventar</RouterLink>
      <RouterLink to="/analytics">Auswertung</RouterLink>
      <RouterLink to="/users">Benutzer</RouterLink>
      <RouterLink to="/settings">Einstellungen</RouterLink>
    </nav>
    <button class="link" @click="logout">Abmelden</button>
  </header>
  <main><RouterView /></main>
</template>
