<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, kindLabels, type Location, type LocationKind } from '../api'
import LocationNode from '../components/LocationNode'

const all = ref<Location[]>([])
const error = ref('')
const empty = { resource_name: '', resource_email: '' }
const form = ref<{ id: number | null; name: string; kind: LocationKind; parent_id: number | null; notes: string
  resource_name: string; resource_email: string }>(
  { id: null, name: '', kind: 'site', parent_id: null, notes: '', ...empty })

const allowedParents: Record<LocationKind, (LocationKind | null)[]> = {
  site: [null], building: ['site'], floor: ['building'], room: ['floor', 'building', 'site'],
}
const parentOptions = computed(() => all.value.filter((l) => allowedParents[form.value.kind].includes(l.kind)))
const needsParent = computed(() => !allowedParents[form.value.kind].includes(null))

function children(id: number | null) {
  return all.value.filter((l) => l.parent_id === id).sort((a, b) => a.name.localeCompare(b.name))
}

async function load() {
  all.value = await api<Location[]>('/api/locations')
}

function edit(l: Location) {
  form.value = { ...l }
}

function addBelow(l: Location) {
  const next: Record<LocationKind, LocationKind> = { site: 'building', building: 'floor', floor: 'room', room: 'room' }
  form.value = { id: null, name: '', kind: next[l.kind], parent_id: l.id, notes: '', ...empty }
}

function reset() {
  form.value = { id: null, name: '', kind: 'site', parent_id: null, notes: '', ...empty }
}

async function save() {
  error.value = ''
  const isRoom = form.value.kind === 'room'
  const body = { name: form.value.name, kind: form.value.kind, parent_id: form.value.parent_id, notes: form.value.notes,
    resource_name: isRoom ? form.value.resource_name.trim() : '', resource_email: isRoom ? form.value.resource_email.trim() : '' }
  try {
    if (form.value.id) await api(`/api/locations/${form.value.id}`, { method: 'PUT', body })
    else await api('/api/locations', { method: 'POST', body })
    reset()
    await load()
  } catch (e: any) {
    error.value = e.message
  }
}

async function remove(l: Location) {
  if (!confirm(`„${l.name}“ und alles darunter löschen? Geräte bleiben erhalten, verlieren aber die Raumzuordnung.`)) return
  await api(`/api/locations/${l.id}`, { method: 'DELETE' })
  await load()
}

onMounted(load)
</script>

<template>
  <h1>Standorte, Gebäude und Räume</h1>
  <div style="display: grid; grid-template-columns: 1fr 360px; gap: 24px; align-items: start">
    <div class="card tree">
      <p v-if="!all.length" class="muted">Noch nichts angelegt. Beginne rechts mit einem Standort.</p>
      <ul>
        <template v-for="l in children(null)" :key="l.id">
          <li>
            <LocationNode :node="l" :children="children" @edit="edit" @add="addBelow" @remove="remove" />
          </li>
        </template>
      </ul>
    </div>
    <div class="card">
      <h2 style="margin-top: 0">{{ form.id ? 'Bearbeiten' : 'Neu anlegen' }}</h2>
      <form class="stack" @submit.prevent="save">
        <label>Ebene
          <select v-model="form.kind" @change="form.parent_id = null">
            <option v-for="(label, k) in kindLabels" :key="k" :value="k">{{ label }}</option>
          </select>
        </label>
        <label v-if="needsParent">Liegt in
          <select v-model="form.parent_id" required>
            <option v-for="p in parentOptions" :key="p.id" :value="p.id">{{ kindLabels[p.kind] }}: {{ p.name }}</option>
          </select>
        </label>
        <label>Name <input v-model="form.name" required /></label>
        <template v-if="form.kind === 'room'">
          <label>Meetingraum (Name in Outlook/Teams)
            <input v-model="form.resource_name" placeholder="z. B. MR Gebäude A 1.12" maxlength="256" /></label>
          <label>Outlook-Ressource (E-Mail-Adresse)
            <input v-model="form.resource_email" type="email" placeholder="z. B. mr-a-1.12@firma.de" maxlength="256" /></label>
          <p class="muted" style="margin: 0">Leer lassen: Der Agent trägt das Ressourcenkonto der Teams-Rooms-App selbst ein.</p>
        </template>
        <label>Notizen <textarea v-model="form.notes" rows="2" /></label>
        <p v-if="error" class="error">{{ error }}</p>
        <div class="toolbar">
          <button type="submit">Speichern</button>
          <button v-if="form.id || form.parent_id" type="button" class="secondary" @click="reset">Abbrechen</button>
        </div>
      </form>
    </div>
  </div>
</template>

