<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  api, deviceKindLabels, kindLabels, statusLabels,
  type CredentialProfile, type Device, type Location, type LocationKind, type Status,
} from '../api'

/** Standorte, Gebaeude, Etagen und Raeume: Baum links, Details des gewaehlten Eintrags rechts. */
const route = useRoute()
const router = useRouter()
const all = ref<Location[]>([])
const devices = ref<Device[]>([])
const profiles = ref<CredentialProfile[]>([])
const search = ref('')
const open = ref(new Set<number>())
const selectedId = ref<number | null>(null)
const msg = ref('')
const error = ref('')

const CHILD_KINDS: Record<LocationKind, LocationKind[]> = {
  site: ['building', 'room'], building: ['floor', 'room'], floor: ['room'], room: [],
}
const PARENT_KINDS: Record<LocationKind, (LocationKind | null)[]> = {
  site: [null], building: ['site'], floor: ['building'], room: ['floor', 'building', 'site'],
}
const ORDER: Record<Status, number> = { offline: 0, warning: 1, unknown: 2, online: 3 }

const byId = computed(() => new Map(all.value.map((l) => [l.id, l])))
const selected = computed(() => (selectedId.value ? byId.value.get(selectedId.value) ?? null : null))

function kids(id: number | null) {
  return all.value.filter((l) => l.parent_id === id).sort((a, b) =>
    (a.kind === 'room' ? 1 : 0) - (b.kind === 'room' ? 1 : 0) || a.name.localeCompare(b.name, 'de', { numeric: true }))
}
function path(l: Location | null | undefined): Location[] {
  const out: Location[] = []
  let n = l
  while (n) { out.unshift(n); n = n.parent_id ? byId.value.get(n.parent_id) : undefined }
  return out
}
function roomsBelow(id: number): Location[] {
  return kids(id).flatMap((k) => (k.kind === 'room' ? [k] : roomsBelow(k.id)))
}
function roomDevices(id: number) { return devices.value.filter((d) => d.room_id === id) }
function roomStatus(id: number): Status | null {
  const ds = roomDevices(id)
  if (!ds.length) return null
  return ds.map((d) => d.status).sort((a, b) => ORDER[a] - ORDER[b])[0]
}
function problemsBelow(id: number) {
  return roomsBelow(id).filter((r) => ['offline', 'warning'].includes(roomStatus(r.id) ?? '')).length
}

// Suche: Treffer plus ihre uebergeordneten Eintraege
const visible = computed<Set<number> | null>(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return null
  const keep = new Set<number>()
  for (const l of all.value) {
    if (`${l.name} ${l.resource_name} ${l.resource_email}`.toLowerCase().includes(q)) path(l).forEach((p) => keep.add(p.id))
  }
  return keep
})
const rows = computed(() => {
  const out: { l: Location; depth: number }[] = []
  const walk = (parent: number | null, depth: number) => {
    for (const l of kids(parent)) {
      if (visible.value && !visible.value.has(l.id)) continue
      out.push({ l, depth })
      if (visible.value || open.value.has(l.id)) walk(l.id, depth + 1)
    }
  }
  walk(null, 0)
  return out
})

function toggle(id: number) {
  const s = new Set(open.value)
  s.has(id) ? s.delete(id) : s.add(id)
  open.value = s
}
function select(l: Location | null) {
  selectedId.value = l?.id ?? null
  msg.value = ''
  error.value = ''
  if (l) { const s = new Set(open.value); path(l).slice(0, -1).forEach((p) => s.add(p.id)); open.value = s }
  router.replace({ query: l ? { id: String(l.id) } : {} })
}

async function load() {
  const [locs, devs, profs] = await Promise.all([
    api<Location[]>('/api/locations'), api<Device[]>('/api/devices'), api<CredentialProfile[]>('/api/credential-profiles'),
  ])
  all.value = locs
  devices.value = devs
  profiles.value = profs
  if (!open.value.size) open.value = new Set(locs.filter((l) => l.kind === 'site').map((l) => l.id))
}

// --- Bearbeiten des gewaehlten Eintrags ---
const form = ref({ name: '', parent_id: null as number | null, notes: '', resource_name: '', resource_email: '',
  credential_profile_id: null as number | null })
const creds = ref<{ profile: CredentialProfile | null; source_name: string | null; device_overrides: number } | null>(null)
watch(selected, async (l) => {
  if (!l) return
  form.value = { name: l.name, parent_id: l.parent_id, notes: l.notes, resource_name: l.resource_name,
    resource_email: l.resource_email, credential_profile_id: l.credential_profile_id }
  creds.value = await api(`/api/locations/${l.id}/credentials`)
  addKind.value = CHILD_KINDS[l.kind][0] ?? 'room'
  addNames.value = ''
})
const parentOptions = computed(() => {
  const l = selected.value
  if (!l) return []
  const own = new Set([l.id, ...roomsBelowAll(l.id)])
  return all.value.filter((p) => PARENT_KINDS[l.kind].includes(p.kind) && !own.has(p.id))
    .map((p) => ({ id: p.id, label: path(p).map((x) => x.name).join(' / ') }))
    .sort((a, b) => a.label.localeCompare(b.label, 'de', { numeric: true }))
})
function roomsBelowAll(id: number): number[] { return kids(id).flatMap((k) => [k.id, ...roomsBelowAll(k.id)]) }

async function save() {
  const l = selected.value!
  error.value = ''
  try {
    await api(`/api/locations/${l.id}`, { method: 'PUT', body: { ...form.value, kind: l.kind,
      resource_name: l.kind === 'room' ? form.value.resource_name.trim() : '',
      resource_email: l.kind === 'room' ? form.value.resource_email.trim() : '' } })
    msg.value = 'Gespeichert.'
    await load()
    creds.value = await api(`/api/locations/${l.id}/credentials`)
  } catch (e: any) { error.value = e.message }
}

async function remove() {
  const l = selected.value!
  const n = roomsBelow(l.id).length
  const what = l.kind === 'room' ? `Raum „${l.name}“` : `„${l.name}“ mit ${n} Raum/Räumen darunter`
  if (!confirm(`${what} löschen? Geräte bleiben erhalten und erscheinen danach unter „Ohne Raum“.`)) return
  await api(`/api/locations/${l.id}`, { method: 'DELETE' })
  const parent = l.parent_id ? byId.value.get(l.parent_id) ?? null : null
  await load()
  select(parent)
}

// --- Mehrere Eintraege auf einmal anlegen ---
const addKind = ref<LocationKind>('site')
const addNames = ref('')
const addList = computed(() => [...new Set(addNames.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean))])
async function addChildren(parent: Location | null) {
  error.value = ''
  const kind = parent ? addKind.value : 'site'
  const existing = new Set(kids(parent?.id ?? null).map((k) => k.name.toLowerCase()))
  const names = addList.value.filter((n) => !existing.has(n.toLowerCase()))
  try {
    for (const name of names) {
      await api('/api/locations', { method: 'POST', body: { name, kind, parent_id: parent?.id ?? null } })
    }
    const skipped = addList.value.length - names.length
    msg.value = `${names.length} ${kindLabels[kind]}${names.length === 1 ? '' : 'e'} angelegt` +
      (skipped ? `, ${skipped} schon vorhanden` : '') + '.'
    addNames.value = ''
    await load()
    if (parent) { const s = new Set(open.value); s.add(parent.id); open.value = s }
  } catch (e: any) { error.value = e.message }
}

const totals = computed(() => ({
  sites: all.value.filter((l) => l.kind === 'site').length,
  buildings: all.value.filter((l) => l.kind === 'building').length,
  rooms: all.value.filter((l) => l.kind === 'room').length,
  withoutDevices: all.value.filter((l) => l.kind === 'room' && !roomDevices(l.id).length).length,
}))
const pluralKind: Record<LocationKind, string> = { site: 'Standorte', building: 'Gebäude', floor: 'Etagen', room: 'Räume' }

onMounted(async () => {
  await load()
  const id = Number(route.query.id)
  if (id && byId.value.get(id)) select(byId.value.get(id)!)
})
</script>

<template>
  <h1>Räume</h1>
  <p class="muted" style="margin-top: -8px">
    {{ totals.sites }} Standorte · {{ totals.buildings }} Gebäude · {{ totals.rooms }} Räume
    <template v-if="totals.withoutDevices"> · {{ totals.withoutDevices }} Räume ohne Geräte</template>
  </p>

  <div class="rooms-layout">
    <!-- Baum -->
    <section class="card tree-card">
      <div class="tree-tools">
        <input v-model="search" placeholder="Suchen: Raum, Gebäude, Outlook-Ressource" />
        <button class="secondary" title="Neuen Standort anlegen" @click="select(null)">+ Standort</button>
      </div>
      <p v-if="!all.length" class="muted">Noch nichts angelegt. Rechts den ersten Standort anlegen.</p>
      <p v-else-if="!rows.length" class="muted">Nichts gefunden.</p>
      <ul class="tree2">
        <li v-for="{ l, depth } in rows" :key="l.id" :class="{ sel: l.id === selectedId }"
            :style="{ paddingLeft: `${depth * 18 + 6}px` }" @click="select(l)">
          <button v-if="l.kind !== 'room'" class="caret" :class="{ open: open.has(l.id) || !!visible }"
                  @click.stop="toggle(l.id)" :aria-label="open.has(l.id) ? 'zuklappen' : 'aufklappen'">▸</button>
          <span v-else class="dot" :class="roomStatus(l.id) ?? 'none'" />
          <span class="t-name" :class="l.kind">{{ l.name }}</span>
          <span v-if="l.kind === 'room' && l.resource_name" class="t-sub">{{ l.resource_name }}</span>
          <span class="t-right">
            <template v-if="l.kind === 'room'">{{ roomDevices(l.id).length || '' }}</template>
            <template v-else>
              <span v-if="problemsBelow(l.id)" class="t-warn">{{ problemsBelow(l.id) }} ⚠</span>
              {{ roomsBelow(l.id).length }} R.
            </template>
          </span>
        </li>
      </ul>
    </section>

    <!-- Details -->
    <section class="card detail-card">
      <p v-if="msg" class="ok-msg">{{ msg }}</p>
      <p v-if="error" class="error">{{ error }}</p>

      <!-- Neuer Standort -->
      <template v-if="!selected">
        <h2>Standorte anlegen</h2>
        <p class="muted">Ein Name pro Zeile. Darunter legst du anschließend Gebäude, Etagen und Räume an.</p>
        <textarea v-model="addNames" rows="4" placeholder="z. B.&#10;Standort Nord&#10;Standort Süd" />
        <div class="row-actions">
          <button :disabled="!addList.length" @click="addChildren(null)">
            {{ addList.length > 1 ? `${addList.length} Standorte anlegen` : 'Standort anlegen' }}</button>
        </div>
        <p class="muted" style="margin-top: 16px">Tipp: Links einen Eintrag anklicken, um ihn zu bearbeiten oder
          etwas darunter anzulegen. Die Pfeile klappen Ebenen auf und zu.</p>
      </template>

      <template v-else>
        <nav class="crumbs">
          <template v-for="(p, i) in path(selected)" :key="p.id">
            <span v-if="i" class="muted"> / </span>
            <button class="link" @click="select(p)">{{ p.name }}</button>
          </template>
        </nav>
        <h2 style="margin: 4px 0 12px">
          <span class="kind-tag">{{ kindLabels[selected.kind] }}</span> {{ selected.name }}
          <RouterLink v-if="selected.kind === 'room'" :to="`/room/${selected.id}`" class="small-link">Raumseite öffnen →</RouterLink>
        </h2>

        <form class="grid2" @submit.prevent="save">
          <label>Name <input v-model="form.name" required maxlength="128" /></label>
          <label v-if="parentOptions.length || selected.parent_id">Liegt in
            <select v-model="form.parent_id">
              <option v-if="selected.kind === 'site'" :value="null">–</option>
              <option v-for="p in parentOptions" :key="p.id" :value="p.id">{{ p.label }}</option>
            </select>
          </label>
          <template v-if="selected.kind === 'room'">
            <label>Meetingraum (Name in Outlook/Teams)
              <input v-model="form.resource_name" maxlength="256" placeholder="leer = vom Agent übernehmen" /></label>
            <label>Outlook-Ressource (E-Mail)
              <input v-model="form.resource_email" type="email" maxlength="256" placeholder="leer = vom Agent übernehmen" /></label>
          </template>
          <label>Crestron-Zugangsdaten
            <select v-model="form.credential_profile_id">
              <option :value="null">Geerbt</option>
              <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }} ({{ p.username || 'ohne Benutzer' }})</option>
            </select>
            <span class="hint">
              <template v-if="creds?.profile">Gilt: <strong>{{ creds.profile.name }}</strong>
                <template v-if="creds.source_name && creds.source_name !== selected.name"> – von {{ creds.source_name }}</template>
                <template v-else-if="!creds.source_name"> – Standardprofil</template></template>
              <template v-else>Kein Profil hinterlegt. <RouterLink to="/settings">Unter Einstellungen anlegen</RouterLink></template>
              <template v-if="creds?.device_overrides"> · {{ creds.device_overrides }} Gerät(e) mit eigenen Zugangsdaten</template>
            </span>
          </label>
          <label class="full">Notizen <textarea v-model="form.notes" rows="2" /></label>
          <div class="row-actions full">
            <button type="submit">Speichern</button>
            <button type="button" class="danger" @click="remove">Löschen</button>
          </div>
        </form>

        <!-- Darunter -->
        <template v-if="selected.kind !== 'room'">
          <h3>Darunter</h3>
          <table v-if="kids(selected.id).length" class="compact">
            <tbody>
              <tr v-for="k in kids(selected.id)" :key="k.id" class="clickable" @click="select(k)">
                <td style="width: 90px" class="muted">{{ kindLabels[k.kind] }}</td>
                <td><span v-if="k.kind === 'room'" class="dot" :class="roomStatus(k.id) ?? 'none'" /><strong>{{ k.name }}</strong>
                  <span v-if="k.resource_name" class="muted"> · {{ k.resource_name }}</span></td>
                <td class="muted" style="text-align: right">
                  {{ k.kind === 'room' ? `${roomDevices(k.id).length} Geräte` : `${roomsBelow(k.id).length} Räume` }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted">Noch nichts angelegt.</p>

          <div class="add-box">
            <div class="add-head">
              <strong>Hinzufügen:</strong>
              <label v-for="k in CHILD_KINDS[selected.kind]" :key="k" class="inline">
                <input v-model="addKind" type="radio" :value="k" /> {{ pluralKind[k] }}</label>
            </div>
            <textarea v-model="addNames" rows="4"
              :placeholder="addKind === 'room' ? 'Ein Raum pro Zeile, z. B.\nRaum 1.12\nRaum 1.14\nBesprechung 2.01' : 'Ein Name pro Zeile'" />
            <div class="row-actions">
              <button :disabled="!addList.length" @click="addChildren(selected)">
                {{ addList.length ? `${addList.length} ${addList.length === 1 ? kindLabels[addKind] : pluralKind[addKind]} anlegen` : 'Anlegen' }}</button>
              <span class="muted">unter „{{ selected.name }}“</span>
            </div>
          </div>
        </template>

        <!-- Geraete im Raum -->
        <template v-else>
          <h3>Geräte im Raum</h3>
          <table v-if="roomDevices(selected.id).length" class="compact">
            <tbody>
              <tr v-for="d in roomDevices(selected.id)" :key="d.id">
                <td><RouterLink :to="`/devices/${d.id}`">{{ d.name }}</RouterLink></td>
                <td class="muted">{{ deviceKindLabels[d.kind] }}{{ d.model ? ` · ${d.model}` : '' }}</td>
                <td><span class="badge" :class="d.status">{{ statusLabels[d.status] }}</span></td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted">Noch keine Geräte. Teams-Rooms-PCs und neu gefundene Geräte ordnest du unter
            <RouterLink to="/devices?room=0">Geräte → Ohne Raum</RouterLink> zu.</p>
        </template>
      </template>
    </section>
  </div>
</template>

<style scoped>
.rooms-layout { display: grid; grid-template-columns: minmax(320px, 420px) 1fr; gap: 20px; align-items: start; }
.tree-card { padding: 12px; position: sticky; top: 12px; max-height: calc(100vh - 140px); overflow: auto; }
.tree-tools { display: flex; gap: 8px; margin-bottom: 8px; }
.tree-tools input { flex: 1; min-width: 0; }
.tree2 { list-style: none; margin: 0; padding: 0; }
.tree2 li { display: flex; align-items: center; gap: 6px; padding: 5px 8px 5px 6px; border-radius: 6px; cursor: pointer; }
.tree2 li:hover { background: #f1f4f9; }
.tree2 li.sel { background: #e6eefc; }
.caret { background: none; border: none; color: var(--muted); padding: 0; width: 16px; transition: transform 0.12s; }
.caret.open { transform: rotate(90deg); }
.tree2 .dot { margin: 0 3px 0 3px; width: 9px; height: 9px; flex: none; }
.dot.none { background: #d7dce3; }
.t-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.t-name.site { font-weight: 700; } .t-name.building { font-weight: 600; } .t-name.floor { font-weight: 500; }
.t-sub { color: var(--muted); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.t-right { margin-left: auto; color: var(--muted); font-size: 12px; white-space: nowrap; }
.t-warn { color: var(--warn); font-weight: 600; margin-right: 6px; }
.detail-card { padding: 20px; }
.crumbs { font-size: 13px; }
.kind-tag { font-size: 12px; font-weight: 600; color: var(--accent); background: #e6eefc; border-radius: 10px;
  padding: 2px 8px; vertical-align: middle; }
.small-link { font-size: 13px; font-weight: 400; margin-left: 8px; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; }
.grid2 .full { grid-column: 1 / -1; }
.hint { font-size: 12px; color: var(--muted); }
.row-actions { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
h3 { margin: 24px 0 8px; font-size: 15px; }
table.compact td { padding: 6px 10px; }
.add-box { margin-top: 12px; border: 1px dashed var(--line); border-radius: 8px; padding: 12px; background: #fafbfc; }
.add-head { display: flex; gap: 14px; align-items: center; margin-bottom: 8px; }
.add-box textarea, .detail-card > textarea { width: 100%; box-sizing: border-box; }
.ok-msg { color: var(--ok); margin: 0 0 8px; }
tr.clickable { cursor: pointer; }
tr.clickable:hover td { background: #f5f8fc; }
</style>
