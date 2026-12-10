<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'

const route = useRoute()
const router = useRouter()
const showNav = computed(() => !route.meta.public)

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
      <RouterLink to="/rooms">Räume</RouterLink>
      <RouterLink to="/devices">Geräte</RouterLink>
      <RouterLink to="/inventory">Inventar</RouterLink>
      <RouterLink to="/analytics">Auswertung</RouterLink>
      <RouterLink to="/users">Benutzer</RouterLink>
    </nav>
    <button class="link" @click="logout">Abmelden</button>
  </header>
  <main><RouterView /></main>
</template>
