<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type User } from '../api'

const users = ref<User[]>([])
const me = ref<User | null>(null)
const newUser = ref({ username: '', password: '' })
const pw = ref({ old_password: '', new_password: '' })
const msg = ref('')
const error = ref('')

async function load() {
  ;[users.value, me.value] = await Promise.all([api<User[]>('/api/users'), api<User>('/api/me')])
}

async function run(fn: () => Promise<unknown>, ok: string) {
  msg.value = ''; error.value = ''
  try { await fn(); msg.value = ok; await load() } catch (e: any) { error.value = e.message }
}

const create = () => run(async () => {
  await api('/api/users', { method: 'POST', body: newUser.value })
  newUser.value = { username: '', password: '' }
}, 'Benutzer angelegt.')
const changePw = () => run(async () => {
  await api('/api/me/password', { method: 'POST', body: pw.value })
  pw.value = { old_password: '', new_password: '' }
}, 'Passwort geändert.')
const remove = (u: User) => confirm(`${u.username} löschen?`) && run(() => api(`/api/users/${u.id}`, { method: 'DELETE' }), 'Benutzer gelöscht.')

onMounted(load)
</script>

<template>
  <h1>Benutzer</h1>
  <p v-if="msg" class="notice">{{ msg }}</p>
  <p v-if="error" class="error">{{ error }}</p>
  <table style="max-width: 520px">
    <tbody>
      <tr v-for="u in users" :key="u.id">
        <td>{{ u.username }} <span v-if="u.id === me?.id" class="muted">(du)</span></td>
        <td style="text-align: right"><button v-if="u.id !== me?.id" class="danger" @click="remove(u)">Löschen</button></td>
      </tr>
    </tbody>
  </table>
  <h2>Benutzer anlegen</h2>
  <form class="row" @submit.prevent="create">
    <label>Benutzername <input v-model="newUser.username" required /></label>
    <label>Passwort (mind. 10 Zeichen) <input v-model="newUser.password" type="password" minlength="10" autocomplete="new-password" required /></label>
    <button type="submit">Anlegen</button>
  </form>
  <h2>Eigenes Passwort ändern</h2>
  <form class="row" @submit.prevent="changePw">
    <label>Altes Passwort <input v-model="pw.old_password" type="password" autocomplete="current-password" required /></label>
    <label>Neues Passwort <input v-model="pw.new_password" type="password" minlength="10" autocomplete="new-password" required /></label>
    <button type="submit">Ändern</button>
  </form>
</template>
