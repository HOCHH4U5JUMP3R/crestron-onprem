<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { deviceKindLabels, kindLabels, locationPath, type Device, type DeviceKind, type Location } from '../api'

const props = defineProps<{ device?: Device | null; locations: Location[]; presetRoom?: number | null }>()
const emit = defineEmits<{ save: [body: Record<string, unknown>]; cancel: [] }>()

const empty = () => ({
  name: '', kind: 'cresnext' as DeviceKind, ip: '', room_id: props.presetRoom ?? null as number | null,
  model: '', serial: '', mac: '', firmware: '', hostname: '', notes: '', username: '', password: '', mdc_id: 0,
})
const form = ref(empty())

watch(() => props.device, (d) => {
  form.value = d ? { ...empty(), ...d, password: '' } : empty()
}, { immediate: true })

const rooms = computed(() => props.locations.filter((l) => l.kind === 'room')
  .map((r) => ({ id: r.id, label: locationPath(r.id, props.locations) }))
  .sort((a, b) => a.label.localeCompare(b.label)))

function submit() {
  const body: Record<string, unknown> = { ...form.value }
  if (!form.value.password) body.password = null
  emit('save', body)
}
</script>

<template>
  <form class="stack" @submit.prevent="submit">
    <label>Name <input v-model="form.name" required placeholder="z. B. Raum 3.14 Touchpanel" /></label>
    <label>Typ
      <select v-model="form.kind">
        <option v-for="(label, k) in deviceKindLabels" :key="k" :value="k">{{ label }}</option>
      </select>
    </label>
    <label>Raum
      <select v-model="form.room_id">
        <option :value="null">– kein Raum –</option>
        <option v-for="r in rooms" :key="r.id" :value="r.id">{{ r.label }}</option>
      </select>
    </label>
    <label v-if="form.kind !== 'manual'">IP-Adresse oder Hostname <input v-model="form.ip" /></label>
    <template v-if="form.kind === 'cresnext'">
      <p class="muted" style="margin: 0">Nur ausfüllen, wenn dieses Gerät andere Zugangsdaten hat als das Profil seines
        Raums (Einstellungen → Crestron-Zugangsdaten).</p>
      <label>Eigener Benutzername am Gerät <input v-model="form.username" autocomplete="off" placeholder="leer = Profil des Raums" /></label>
      <label>Passwort am Gerät
        <input v-model="form.password" type="password" autocomplete="new-password"
               :placeholder="device?.has_password ? 'gespeichert, leer lassen zum Beibehalten' : ''" />
      </label>
    </template>
    <label v-if="form.kind === 'samsung_mdc'">MDC-Geräte-ID am Display <input v-model.number="form.mdc_id" type="number" min="0" max="254" /></label>
    <details>
      <summary class="muted">Inventardaten von Hand pflegen</summary>
      <div class="stack" style="margin-top: 8px">
        <label>Modell <input v-model="form.model" /></label>
        <label>Seriennummer <input v-model="form.serial" /></label>
        <label>MAC-Adresse <input v-model="form.mac" /></label>
        <label>Firmware <input v-model="form.firmware" /></label>
        <label>Hostname <input v-model="form.hostname" /></label>
      </div>
    </details>
    <label>Notizen <textarea v-model="form.notes" rows="2" /></label>
    <p class="muted" v-if="form.kind === 'mtr_pc'">Nach dem Speichern auf der Geräteseite einen Agent-Schlüssel erzeugen.</p>
    <div class="toolbar">
      <button type="submit">Speichern</button>
      <button type="button" class="secondary" @click="emit('cancel')">Abbrechen</button>
    </div>
  </form>
</template>
