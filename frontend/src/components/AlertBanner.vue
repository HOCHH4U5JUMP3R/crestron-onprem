<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, fmtTime, type AlertsResponse, type OpenAlert } from '../api'
import { scope, withScope } from '../scope'

/** Offene Alarme oben auf der Seite, mit Ton bei neuen unquittierten Alarmen. readonly = Wandanzeige. */
const props = defineProps<{ readonly?: boolean; compact?: boolean; max?: number }>()
const open = ref<OpenAlert[]>([])
const error = ref('')
let timer: number | undefined
let audio: AudioContext | null = null
const soundOn = ref(false)
const known = new Set<string>()

const unacked = computed(() => open.value.filter((a) => !a.ack_at))
// Unquittierte zuerst; in der kompakten Ansicht hoechstens max Eintraege
const shown = computed(() => {
  const list = [...open.value].sort((a, b) => Number(!!a.ack_at) - Number(!!b.ack_at) || a.since.localeCompare(b.since))
  return props.max ? list.slice(0, props.max) : list
})
const hidden = computed(() => open.value.length - shown.value.length)

function beep() {
  if (!audio || audio.state !== 'running') return
  const t = audio.currentTime
  for (const [i, f] of [880, 660, 880].entries()) {
    const o = audio.createOscillator(), g = audio.createGain()
    o.frequency.value = f
    g.gain.setValueAtTime(0.0001, t + i * 0.25)
    g.gain.exponentialRampToValueAtTime(0.3, t + i * 0.25 + 0.02)
    g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.25 + 0.22)
    o.connect(g).connect(audio.destination)
    o.start(t + i * 0.25)
    o.stop(t + i * 0.25 + 0.24)
  }
}

async function enableSound() {
  try {
    audio = audio ?? new AudioContext()
    await audio.resume()
    soundOn.value = audio.state === 'running'
    if (soundOn.value) beep()
  } catch { soundOn.value = false }
}

function sinceText(ts: string) {
  const min = Math.max(0, Math.round((Date.now() - Date.parse(ts)) / 60000))
  if (min < 60) return `${min} min`
  const h = Math.floor(min / 60)
  return h < 24 ? `${h} h ${min % 60} min` : `${Math.floor(h / 24)} T ${h % 24} h`
}

let lastBeep = 0
async function load() {
  try {
    const r = await api<AlertsResponse>(withScope('/api/alerts'))
    open.value = r.open
    error.value = ''
    // Ton bei neuen unquittierten Alarmen, danach alle 5 Minuten, solange etwas unquittiert ist
    const keys = r.open.filter((a) => !a.ack_at).map((a) => `${a.room_id}|${a.problems.join(';')}`)
    const fresh = keys.some((k) => !known.has(k))
    keys.forEach((k) => known.add(k))
    if (fresh || (keys.length && Date.now() - lastBeep > 5 * 60_000)) {
      beep()
      lastBeep = Date.now()
    }
  } catch (e: any) {
    error.value = e.message
  }
}

async function ack(a: OpenAlert) {
  await api(`/api/alerts/${a.room_id}/ack`, { method: 'POST' })
  await load()
}

watch(scope, load)
watch(unacked, (v) => { document.title = v.length ? `(${v.length}) Alarm – Crestron` : 'Crestron On-Premise' })
onMounted(() => {
  try { audio = new AudioContext(); soundOn.value = audio.state === 'running' } catch { /* kein Ton */ }
  load()
  timer = window.setInterval(load, 15000)
})
onUnmounted(() => { window.clearInterval(timer); audio?.close() })
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>
  <template v-if="props.compact">
    <div v-for="a in shown" :key="a.room_id" class="alarm compact" :class="{ acked: a.ack_at }">
      <div class="alarm-line">
        <strong>{{ a.room_name }}</strong>
        <span class="alarm-what">{{ a.problems.map((p) => p.replace(/^[^:]+: /, '')).join(', ') }}</span>
        <span class="alarm-since">{{ a.ack_at ? '✓ ' : '' }}{{ sinceText(a.since) }}</span>
      </div>
    </div>
    <p v-if="hidden > 0" class="alarm-more">+ {{ hidden }} weitere Störung{{ hidden > 1 ? 'en' : '' }}</p>
  </template>
  <div v-else v-for="a in open" :key="a.room_id" class="alarm" :class="{ acked: a.ack_at }">
    <div class="alarm-head">
      <strong>{{ a.ack_at ? 'Quittiert' : 'Alarm' }}: {{ a.room_name }}</strong>
      <span class="muted">{{ a.path }} · seit {{ props.compact ? sinceText(a.since) : fmtTime(a.since) }}</span>
      <span v-if="a.ack_at" class="muted">· quittiert von {{ a.ack_by }}<template v-if="!props.compact">, {{ fmtTime(a.ack_at) }}</template></span>
      <span style="margin-left: auto" />
      <RouterLink v-if="!props.readonly" :to="`/room/${a.room_id}`">Raum öffnen</RouterLink>
      <button v-if="!props.readonly && !a.ack_at" @click="ack(a)">Quittieren</button>
    </div>
    <ul><li v-for="p in a.problems" :key="p">{{ p }}</li></ul>
  </div>
  <p v-if="unacked.length && !soundOn" class="muted">
    <button class="secondary" @click="enableSound">Ton für Alarme einschalten</button>
    Der Browser spielt Töne erst nach einem Klick ab.
  </p>
</template>
