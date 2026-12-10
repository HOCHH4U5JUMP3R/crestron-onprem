<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()
const username = ref('')
const password = ref('')
const error = ref('')

async function submit() {
  error.value = ''
  try {
    await api('/api/login', { method: 'POST', body: { username: username.value, password: password.value } })
    router.push('/overview')
  } catch (e: any) {
    error.value = e.message
  }
}
</script>

<template>
  <div class="card" style="max-width: 360px; margin: 80px auto">
    <h1>Crestron On-Premise</h1>
    <form class="stack" @submit.prevent="submit">
      <label>Benutzername <input v-model="username" autocomplete="username" required /></label>
      <label>Passwort <input v-model="password" type="password" autocomplete="current-password" required /></label>
      <p v-if="error" class="error">{{ error }}</p>
      <button type="submit">Anmelden</button>
    </form>
  </div>
</template>
