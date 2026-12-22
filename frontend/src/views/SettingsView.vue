<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type CredentialProfile, type Scope, type SettingsMap } from '../api'

/** Einstellungen, die sonst in der .env stehen, plus Crestron-Zugangsdaten. */
const s = ref<SettingsMap | null>(null)
const v = ref<Record<string, any>>({})
const msg = ref<Record<string, string>>({})
const err = ref<Record<string, string>>({})
const origin = window.location.origin
const DAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']

async function load() {
  s.value = await api<SettingsMap>('/api/settings')
  const out: Record<string, any> = {}
  for (const [k, x] of Object.entries(s.value)) out[k] = Array.isArray(x.value) ? [...x.value] : x.value
  out.alert_delay_min = Math.round((out.alert_delay ?? 300) / 60)
  out.agent_timeout_min = Math.round((out.agent_timeout ?? 300) / 60)
  v.value = out
}

async function save(section: string, values: Record<string, any>) {
  msg.value[section] = ''
  err.value[section] = ''
  try {
    s.value = await api<SettingsMap>('/api/settings', { method: 'PUT', body: values })
    await load()
    msg.value[section] = 'Gespeichert.'
  } catch (e: any) {
    err.value[section] = typeof e.detail === 'object' ? Object.entries(e.detail).map(([k, m]) => `${label[k] ?? k}: ${m}`).join(' · ') : e.message
  }
}
async function reset(section: string, keys: string[]) {
  if (!confirm('Auf die Werte aus der .env zurücksetzen?')) return
  await save(section, Object.fromEntries(keys.map((k) => [k, null])))
}
async function generate(section: string, key: string, warning: string) {
  if (s.value?.[key]?.value && !confirm(warning)) return
  await api(`/api/settings/generate/${key}`, { method: 'POST' })
  await load()
  msg.value[section] = 'Neuer Schlüssel erzeugt.'
}
function fromWeb(keys: string[]) { return keys.some((k) => s.value?.[k]?.source === 'web') }
async function copy(text: string, section: string) {
  try { await navigator.clipboard.writeText(text); msg.value[section] = 'In die Zwischenablage kopiert.' }
  catch { window.prompt('Kopieren mit Strg+C:', text) }
}
const show = ref<Record<string, boolean>>({})
const label: Record<string, string> = {
  work_start: 'Beginn', work_end: 'Ende', work_days: 'Arbeitstage', timezone: 'Zeitzone', alert_delay: 'Verzögerung',
  teams_webhook_url: 'Teams-Webhook', public_url: 'Adresse', agent_timeout: 'Zeitlimit',
}

const installCmd = computed(() =>
  `powershell -ExecutionPolicy Bypass -File .\\install-agent.ps1 -ServerUrl ${origin} -EnrollKey ${v.value.agent_enroll_key || '<Schlüssel>'}`)
const wallScope = ref<number | null>(null)
const scopes = ref<Scope[]>([])
const wallUrl = computed(() => `${origin}/#/wall?key=${v.value.kiosk_key || ''}${wallScope.value != null ? `&standort=${wallScope.value}` : ''}`)
function toggleDay(d: number) {
  const set = new Set<number>(v.value.work_days ?? [])
  set.has(d) ? set.delete(d) : set.add(d)
  v.value.work_days = [...set].sort()
}

// --- Zugangsdaten-Profile ---
const profiles = ref<CredentialProfile[]>([])
const pf = ref<{ id: number | null; name: string; username: string; password: string; is_default: boolean } | null>(null)
async function loadProfiles() { profiles.value = await api<CredentialProfile[]>('/api/credential-profiles') }
function editProfile(p?: CredentialProfile) {
  pf.value = p ? { id: p.id, name: p.name, username: p.username, password: '', is_default: p.is_default }
    : { id: null, name: profiles.value.length ? '' : 'Standard', username: 'admin', password: '', is_default: !profiles.value.length }
}
async function saveProfile() {
  const p = pf.value!
  err.value.cred = ''
  const body = { name: p.name, username: p.username, password: p.password || (p.id ? null : ''), is_default: p.is_default }
  try {
    await api(p.id ? `/api/credential-profiles/${p.id}` : '/api/credential-profiles', { method: p.id ? 'PUT' : 'POST', body })
    pf.value = null
    msg.value.cred = 'Gespeichert. Die Agents übernehmen die Änderung bei ihrer nächsten Meldung.'
    await loadProfiles()
  } catch (e: any) { err.value.cred = e.message }
}
async function deleteProfile(p: CredentialProfile) {
  const extra = p.used_by ? ` ${p.used_by} Einträge nutzen es und erben danach wieder.` : ''
  if (!confirm(`Profil „${p.name}“ löschen?${extra}`)) return
  await api(`/api/credential-profiles/${p.id}`, { method: 'DELETE' })
  await loadProfiles()
}

onMounted(async () => { load(); loadProfiles(); try { scopes.value = await api<Scope[]>('/api/scopes') } catch { /* leer */ } })
</script>

<template>
  <h1>Einstellungen</h1>
  <p class="muted" style="margin-top: -8px">Änderungen hier gelten sofort und haben Vorrang vor der .env auf dem Server.
    Datenbank, APP_SECRET und erster Administrator bleiben in der .env.</p>

  <div v-if="s" class="settings">
    <!-- Crestron -->
    <section class="card">
      <h2>Crestron-Zugangsdaten</h2>
      <p class="muted">Mit diesen Konten fragen die Agents Touchpanels und AirMedia ab. Das <strong>Standardprofil</strong> gilt
        überall. Abweichende Profile weist du unter <RouterLink to="/rooms">Räume</RouterLink> einem Standort, Gebäude oder
        Raum zu; alles darunter erbt es. Einzelne Geräte können auf ihrer Geräteseite eigene Zugangsdaten bekommen.</p>
      <table v-if="profiles.length">
        <thead><tr><th>Profil</th><th>Benutzer</th><th>Passwort</th><th>Verwendet</th><th /></tr></thead>
        <tbody>
          <tr v-for="p in profiles" :key="p.id">
            <td><strong>{{ p.name }}</strong> <span v-if="p.is_default" class="tag">Standard</span></td>
            <td>{{ p.username || '–' }}</td>
            <td>{{ p.has_password ? '••••••' : '–' }}</td>
            <td class="muted">{{ p.is_default ? 'überall, wo nichts anderes gilt' : p.used_by ? `${p.used_by} ${p.used_by === 1 ? 'Eintrag' : 'Einträge'}` : 'nirgends' }}</td>
            <td style="text-align: right; white-space: nowrap">
              <button class="link" @click="editProfile(p)">bearbeiten</button> ·
              <button class="link" style="color: var(--bad)" @click="deleteProfile(p)">löschen</button></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="notice">Noch kein Profil. Ohne Zugangsdaten werden Touchpanels und AirMedia zwar gefunden, aber nicht abgefragt.</p>

      <form v-if="pf" class="grid3 subform" @submit.prevent="saveProfile">
        <label>Name <input v-model="pf.name" required maxlength="128" /></label>
        <label>Benutzer <input v-model="pf.username" maxlength="128" autocomplete="off" /></label>
        <label>Passwort <input v-model="pf.password" type="password" autocomplete="new-password"
          :placeholder="pf.id ? 'leer lassen = unverändert' : ''" /></label>
        <label class="inline"><input v-model="pf.is_default" type="checkbox" /> Standardprofil</label>
        <div class="actions"><button type="submit">Speichern</button>
          <button type="button" class="secondary" @click="pf = null">Abbrechen</button></div>
      </form>
      <div v-else class="actions"><button class="secondary" @click="editProfile()">+ Profil anlegen</button></div>
      <p v-if="msg.cred" class="ok-msg">{{ msg.cred }}</p><p v-if="err.cred" class="error">{{ err.cred }}</p>
    </section>

    <!-- Agent -->
    <section class="card">
      <h2>Agents und Registrierung</h2>
      <p class="muted">Mit dem Registrierungsschlüssel melden sich neue Teams-Rooms-PCs selbst an. Bereits angemeldete PCs
        haben eigene Schlüssel und sind von einer Änderung nicht betroffen.</p>
      <label>Registrierungsschlüssel
        <div class="keyrow">
          <input :value="show.enroll ? v.agent_enroll_key : (v.agent_enroll_key ? '•'.repeat(24) : '')" readonly
                 placeholder="nicht gesetzt – Selbstanmeldung aus" />
          <button class="secondary" type="button" @click="show.enroll = !show.enroll" :disabled="!v.agent_enroll_key">{{ show.enroll ? 'Verbergen' : 'Anzeigen' }}</button>
          <button class="secondary" type="button" @click="generate('agent', 'agent_enroll_key', 'Neuen Schlüssel erzeugen? Der alte funktioniert danach nicht mehr für neue Installationen.')">Neu erzeugen</button>
        </div>
      </label>
      <label style="margin-top: 10px">Installationsbefehl für einen PC (im Ordner „agent“, PowerShell als Administrator)
        <div class="keyrow"><code class="cmd">{{ installCmd }}</code>
          <button class="secondary" type="button" :disabled="!v.agent_enroll_key" @click="copy(installCmd, 'agent')">Kopieren</button></div>
      </label>
      <div class="grid3" style="margin-top: 10px">
        <label>PC gilt als offline nach (Minuten ohne Meldung)
          <input v-model.number="v.agent_timeout_min" type="number" min="1" max="1440" /></label>
      </div>
      <div class="actions">
        <button @click="save('agent', { agent_timeout: v.agent_timeout_min * 60 })">Speichern</button>
        <button v-if="fromWeb(['agent_timeout', 'agent_enroll_key'])" class="link" @click="reset('agent', ['agent_timeout', 'agent_enroll_key'])">auf .env zurücksetzen</button>
      </div>
      <p v-if="msg.agent" class="ok-msg">{{ msg.agent }}</p><p v-if="err.agent" class="error">{{ err.agent }}</p>
    </section>

    <!-- Wandanzeige -->
    <section class="card">
      <h2>Wandanzeige</h2>
      <p class="muted">Die Wandanzeige braucht keine Anmeldung; der Schlüssel in der Adresse erlaubt nur das Lesen.
        Für jeden Standort kann ein eigener Bildschirm laufen: Standort wählen und die Adresse dort öffnen.</p>
      <label style="margin-bottom: 10px">Was soll der Bildschirm zeigen?
        <select v-model="wallScope" style="max-width: 360px">
          <option :value="null">Alle Standorte</option>
          <option v-for="s in scopes" :key="s.id" :value="s.id">{{ '\u00a0\u00a0\u00a0'.repeat(s.depth) }}{{ s.name }} ({{ s.rooms }} Räume)</option>
        </select>
      </label>
      <label>Adresse für den Bildschirm
        <div class="keyrow">
          <input :value="v.kiosk_key ? (show.kiosk ? wallUrl : wallUrl.replace(v.kiosk_key, '•'.repeat(16))) : ''" readonly
                 placeholder="nicht eingerichtet – Schlüssel erzeugen" />
          <button class="secondary" type="button" :disabled="!v.kiosk_key" @click="show.kiosk = !show.kiosk">{{ show.kiosk ? 'Verbergen' : 'Anzeigen' }}</button>
          <button class="secondary" type="button" :disabled="!v.kiosk_key" @click="copy(wallUrl, 'wall')">Kopieren</button>
          <a v-if="v.kiosk_key" :href="wallUrl" target="_blank" class="btnlink">Öffnen</a>
          <button class="secondary" type="button" @click="generate('wall', 'kiosk_key', 'Neuen Schlüssel erzeugen? Die Wandanzeige muss danach mit der neuen Adresse geöffnet werden.')">{{ v.kiosk_key ? 'Neu erzeugen' : 'Schlüssel erzeugen' }}</button>
        </div>
      </label>
      <p v-if="msg.wall" class="ok-msg">{{ msg.wall }}</p>
    </section>

    <!-- Alarme -->
    <section class="card">
      <h2>Alarme</h2>
      <div class="grid3">
        <label>Alarm nach (Minuten, die ein Problem bestehen muss)
          <input v-model.number="v.alert_delay_min" type="number" min="0" max="1440" /></label>
        <label class="span2">Teams-Webhook (optional, Workflows → „Beim Empfang einer Webhookanfrage in einem Kanal posten“)
          <input v-model="v.teams_webhook_url" placeholder="leer = keine Nachrichten in Teams" /></label>
        <label class="span2">Adresse des Webinterfaces (für „Raum öffnen“ in Teams)
          <div class="keyrow"><input v-model="v.public_url" :placeholder="origin" />
            <button class="secondary" type="button" @click="v.public_url = origin">Diese Adresse</button></div></label>
      </div>
      <div class="actions">
        <button @click="save('alerts', { alert_delay: v.alert_delay_min * 60, teams_webhook_url: v.teams_webhook_url, public_url: v.public_url })">Speichern</button>
        <button v-if="fromWeb(['alert_delay', 'teams_webhook_url', 'public_url'])" class="link"
                @click="reset('alerts', ['alert_delay', 'teams_webhook_url', 'public_url'])">auf .env zurücksetzen</button>
      </div>
      <p v-if="msg.alerts" class="ok-msg">{{ msg.alerts }}</p><p v-if="err.alerts" class="error">{{ err.alerts }}</p>
    </section>

    <!-- Arbeitszeit -->
    <section class="card">
      <h2>Arbeitszeit für die Auslastung</h2>
      <div class="grid3">
        <label>Beginn <select v-model.number="v.work_start"><option v-for="h in 24" :key="h" :value="h - 1">{{ h - 1 }}:00</option></select></label>
        <label>Ende <select v-model.number="v.work_end"><option v-for="h in 24" :key="h" :value="h">{{ h }}:00</option></select></label>
        <label>Zeitzone <input v-model="v.timezone" /></label>
      </div>
      <div class="days">
        <label v-for="(d, i) in DAYS" :key="d" class="inline">
          <input type="checkbox" :checked="(v.work_days ?? []).includes(i + 1)" @change="toggleDay(i + 1)" /> {{ d }}</label>
      </div>
      <div class="actions">
        <button @click="save('work', { work_start: v.work_start, work_end: v.work_end, work_days: v.work_days, timezone: v.timezone })">Speichern</button>
        <button v-if="fromWeb(['work_start', 'work_end', 'work_days', 'timezone'])" class="link"
                @click="reset('work', ['work_start', 'work_end', 'work_days', 'timezone'])">auf .env zurücksetzen</button>
      </div>
      <p v-if="msg.work" class="ok-msg">{{ msg.work }}</p><p v-if="err.work" class="error">{{ err.work }}</p>
    </section>
  </div>
</template>

<style scoped>
.settings { display: grid; gap: 16px; max-width: 980px; }
.settings h2 { margin: 0 0 6px; font-size: 17px; }
.settings .muted { margin: 0 0 10px; }
.grid3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px 16px; align-items: end; }
.span2 { grid-column: span 2; }
.subform { margin-top: 12px; padding: 12px; border: 1px dashed var(--line); border-radius: 8px; background: #fafbfc; }
.actions { display: flex; gap: 12px; align-items: center; margin-top: 12px; }
.keyrow { display: flex; gap: 8px; align-items: center; }
.keyrow input { flex: 1; min-width: 0; font-family: ui-monospace, monospace; }
.cmd { flex: 1; display: block; padding: 6px 8px; background: #f3f5f8; border: 1px solid var(--line); border-radius: 6px;
  font-size: 12.5px; overflow-x: auto; white-space: nowrap; color: var(--text); }
.days { display: flex; gap: 16px; margin-top: 12px; }
.tag { font-size: 11px; font-weight: 600; color: var(--accent); background: #e6eefc; border-radius: 8px; padding: 1px 6px; }
.btnlink { padding: 6px 12px; border: 1px solid var(--accent); border-radius: 6px; font-size: 14px; }
.ok-msg { color: var(--ok); margin: 8px 0 0; }
.error { margin: 8px 0 0; }
</style>
