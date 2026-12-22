<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, type Wallboard, type WallRoom } from '../api'
import AlertBanner from '../components/AlertBanner.vue'
import { setKioskScope, withScope } from '../scope'

/** Wandanzeige fuer den Monitor im Buero: #/wall?key=<KIOSK_KEY>[&standort=<ID>]. Nur lesend, ohne Anmeldung. */
const route = useRoute()
const ready = ref(false)
const data = ref<Wallboard | null>(null)
const error = ref('')
const clock = ref('')
const date = ref('')
let timers: number[] = []

async function load() {
  try {
    data.value = await api<Wallboard>(withScope('/api/wallboard'))
    error.value = ''
  } catch (e: any) {
    error.value = e.status === 401 ? 'Schlüssel für die Wandanzeige fehlt oder ist falsch (#/wall?key=…)' : e.message
  }
}

function tick() {
  const n = new Date()
  clock.value = n.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
  date.value = n.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' })
}

/** Raeume nach Standort/Gebaeude gruppiert, Raeume mit Problemen zuerst */
const groups = computed(() => {
  const m = new Map<string, WallRoom[]>()
  for (const r of data.value?.rooms ?? []) {
    const k = r.path || 'Ohne Standort'
    if (!m.has(k)) m.set(k, [])
    m.get(k)!.push(r)
  }
  const order = { offline: 0, warning: 1, unknown: 2, online: 3 }
  return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0]))
    .map(([path, rs]) => ({ path, rooms: rs.sort((a, b) => order[a.status] - order[b.status] || a.name.localeCompare(b.name)) }))
})

const dense = computed(() => (data.value?.rooms.length ?? 0) > 48)
const okRooms = computed(() => (data.value?.rooms ?? []).filter((r) => r.status === 'online').length)
const maxMeetings = computed(() => Math.max(1, ...(data.value?.days ?? []).map((d) => d.meetings)))
const todayIdx = computed(() => {
  const d = data.value?.days ?? []
  const iso = new Date().toLocaleDateString('sv-SE')
  return d.findIndex((x) => x.date === iso)
})

function fmt(n: number | null | undefined, digits = 0) {
  return n == null ? '–' : n.toLocaleString('de-DE', { maximumFractionDigits: digits, minimumFractionDigits: digits })
}

onMounted(() => {
  const key = String(route.query.key || '')
  if (key) sessionStorage.setItem('kioskKey', key)
  const loc = Number(route.query.standort)
  setKioskScope(Number.isFinite(loc) && loc > 0 ? loc : null)
  ready.value = true
  tick()
  load()
  timers = [window.setInterval(tick, 10000), window.setInterval(load, 15000)]
})
onUnmounted(() => timers.forEach((t) => window.clearInterval(t)))
</script>

<template>
  <div v-if="ready" class="wb">
    <header class="wb-head">
      <div><span class="wb-title">Konferenzräume<template v-if="data?.scope"> · {{ data.scope.name }}</template></span><span class="wb-sub">{{ data?.scope?.path ? `${data.scope.path} · ` : '' }}Teams Rooms · Crestron</span></div>
      <div class="wb-clock"><span>{{ clock }}</span><small>{{ date }}</small></div>
    </header>
    <p v-if="error" class="error">{{ error }}</p>

    <section v-if="data" class="wb-kpis">
      <div class="kpi">
        <div class="kpi-label">Räume überwacht</div>
        <div class="kpi-value">{{ data.rooms_total }}</div>
        <div class="kpi-sub">{{ okRooms }} ohne Befund</div>
      </div>
      <div class="kpi meeting">
        <div class="kpi-label">Meeting läuft</div>
        <div class="kpi-value">{{ data.rooms_in_meeting }}</div>
        <div class="kpi-sub">von {{ data.rooms_total }} Räumen</div>
      </div>
      <div class="kpi" :class="data.rooms_with_alarm ? 'bad' : 'good'">
        <div class="kpi-label">Störungen jetzt</div>
        <div class="kpi-value">{{ data.rooms_with_alarm }}</div>
        <div class="kpi-sub">{{ data.alarms_unacked ? `${data.alarms_unacked} unquittiert` : 'alle in Bearbeitung' }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Behoben heute</div>
        <div class="kpi-value">{{ data.resolved_today }}</div>
        <div class="kpi-sub">{{ data.resolved_week }} diese Woche</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Verfügbarkeit Woche</div>
        <div class="kpi-value">{{ fmt(data.availability_week, 1) }}<small> %</small></div>
        <div class="kpi-sub">Ø Behebung {{ data.mttr_week_minutes == null ? '–' : `${data.mttr_week_minutes} min` }}</div>
      </div>
      <div class="kpi meeting">
        <div class="kpi-label">Auslastung Woche</div>
        <div class="kpi-value">{{ fmt(data.utilization_week, 0) }}<small> %</small></div>
        <div class="kpi-sub">Arbeitszeit {{ data.work_hours }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Meetings Woche</div>
        <div class="kpi-value">{{ data.meetings_week }}</div>
        <div class="kpi-sub">{{ fmt(data.meeting_hours_week, 1) }} Std. gesamt</div>
      </div>
    </section>

    <section v-if="data" class="wb-main">
      <div class="wb-rooms">
        <div v-for="g in groups" :key="g.path" class="wb-group">
          <div class="wb-group-name">{{ g.path }}</div>
          <div class="wb-tiles" :class="{ dense }">
            <div v-for="r in g.rooms" :key="r.id" class="tile" :class="[r.status, { meet: r.in_meeting, 'has-alarm': r.alarm === 'open' }]"
              :title="[r.resource_name, ...r.problems].filter(Boolean).join('\n')">
              <span class="tile-name">{{ r.name }}</span>
              <span class="tile-state">{{ r.in_meeting ? 'Meeting' : r.alarm ? 'Störung' : r.status === 'online' ? 'frei' : r.status === 'warning' ? 'Warnung' : r.status === 'offline' ? 'offline' : '–' }}</span>
            </div>
          </div>
        </div>
        <div class="wb-legend">
          <span><i class="sw online" />ok</span><span><i class="sw meet" />Meeting</span>
          <span><i class="sw warning" />Warnung</span><span><i class="sw offline" />offline / Störung</span><span><i class="sw unknown" />unbekannt</span>
        </div>
      </div>

      <aside class="wb-side">
        <h3>Aktuelle Störungen</h3>
        <AlertBanner readonly compact :max="4" />
        <p v-if="!data.rooms_with_alarm" class="wb-none">Keine offenen Störungen</p>

        <h3>Meistgenutzte Räume</h3>
        <ol class="wb-top dense">
          <li v-for="(r, i) in data.top_rooms" :key="r.id">
            <span class="top-rank">{{ i + 1 }}</span>
            <span class="top-name">{{ r.name }}<small>{{ r.path }}</small></span>
            <span class="top-bar"><i :style="{ width: `${(r.meeting_hours / (data.top_rooms[0]?.meeting_hours || 1)) * 100}%` }" /></span>
            <span class="top-val">{{ fmt(r.meeting_hours, 1) }} h<small>{{ r.utilization == null ? '' : `${fmt(r.utilization, 0)} %` }}</small></span>
          </li>
          <li v-if="!data.top_rooms.length" class="wb-none-small">Diese Woche noch keine Meetings</li>
        </ol>

        <h3>Diese Woche</h3>
        <svg class="wb-week" viewBox="0 0 420 170" role="img" aria-label="Meetings und Störungen je Wochentag">
          <g v-for="(d, i) in data.days" :key="d.date">
            <rect :x="12 + i * 58" :y="130 - (d.meetings / maxMeetings) * 100" width="34" :height="(d.meetings / maxMeetings) * 100"
              rx="4" :class="['bar', { future: d.future, today: i === todayIdx }]" />
            <text v-if="!d.future" :x="29 + i * 58" :y="124 - (d.meetings / maxMeetings) * 100" text-anchor="middle" class="bar-val">{{ d.meetings }}</text>
            <text :x="29 + i * 58" y="150" text-anchor="middle" :class="['bar-day', { today: i === todayIdx }]">{{ d.day }}</text>
            <g v-if="d.alarms">
              <circle :cx="29 + i * 58" cy="163" r="6" class="alarm-dot" />
              <text :x="29 + i * 58" y="166" text-anchor="middle" class="alarm-n">{{ d.alarms }}</text>
            </g>
          </g>
          <line x1="6" y1="130" x2="414" y2="130" class="axis" />
        </svg>
        <p class="wb-note"><i class="sw meet" /> Meetings je Tag <i class="sw dot" /> Störungen je Tag</p>
      </aside>
    </section>
  </div>
</template>

<style scoped>
.wb { position: fixed; inset: 0; overflow: auto; padding: 1.6vw 2vw; background: #0f1720; color: #e8eef5;
  font-size: clamp(13px, 0.85vw, 20px); }
.wb-head { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 1.2vw; }
.wb-title { font-size: 2.2em; font-weight: 700; margin-right: 0.6em; }
.wb-sub { color: #8b9bb0; font-size: 1.1em; }
.wb-clock { text-align: right; line-height: 1.1; }
.wb-clock span { font-size: 2.6em; font-weight: 600; font-variant-numeric: tabular-nums; display: block; }
.wb-clock small { color: #8b9bb0; font-size: 1em; }
.error { color: #ff8f8f; }

.wb-kpis { display: grid; grid-template-columns: repeat(7, 1fr); gap: 1vw; margin-bottom: 1.2vw; }
.kpi { background: #182330; border-radius: 12px; padding: 0.9em 1.1em; border-top: 4px solid #2f4054; }
.kpi-label { color: #8b9bb0; font-size: 1em; text-transform: uppercase; letter-spacing: 0.04em; }
.kpi-value { font-size: 3.4em; font-weight: 700; line-height: 1.15; font-variant-numeric: tabular-nums; }
.kpi-value small { font-size: 0.45em; color: #8b9bb0; font-weight: 600; }
.kpi-sub { color: #a9b6c6; }
.kpi.meeting { border-top-color: #4c8dff; } .kpi.meeting .kpi-value { color: #7fb0ff; }
.kpi.bad { border-top-color: #ff5a5a; background: #3a1c22; } .kpi.bad .kpi-value { color: #ff8f8f; }
.kpi.good { border-top-color: #2fbf71; } .kpi.good .kpi-value { color: #6fdc9f; }

.wb-main { display: grid; grid-template-columns: 2.2fr 1fr; gap: 1.2vw; align-items: start; }
.wb-group { margin-bottom: 1em; }
.wb-group-name { color: #8b9bb0; margin-bottom: 0.4em; font-weight: 600; }
.wb-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(8.2em, 1fr)); gap: 0.45em; }
.tile { border-radius: 8px; padding: 0.45em 0.6em; background: #1c3b2c; border-left: 5px solid #2fbf71; display: flex;
  flex-direction: column; min-height: 3.1em; }
.tile-name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tile-state { color: #a9b6c6; font-size: 0.9em; }
.tile.warning { background: #3d3216; border-left-color: #f0b429; }
.tile.offline { background: #3a1c22; border-left-color: #ff5a5a; }
.tile.unknown { background: #232c38; border-left-color: #6b7a8f; }
.tile.meet { background: #17305a; border-left-color: #4c8dff; }
.tile.meet .tile-state { color: #a8c8ff; }
.tile.has-alarm { box-shadow: 0 0 0 2px #ff5a5a inset; animation: pulse 2s ease-in-out infinite; }
@keyframes pulse { 50% { box-shadow: 0 0 0 2px rgba(255, 90, 90, 0.25) inset; } }
.wb-legend { display: flex; gap: 1.4em; color: #8b9bb0; margin-top: 0.4em; }
.sw { display: inline-block; width: 0.9em; height: 0.9em; border-radius: 3px; margin-right: 0.4em; vertical-align: -0.1em; }
.sw.online { background: #2fbf71; } .sw.meet { background: #4c8dff; } .sw.warning { background: #f0b429; }
.sw.offline { background: #ff5a5a; } .sw.unknown { background: #6b7a8f; } .sw.dot { background: #ff5a5a; border-radius: 50%; }

.wb-side { background: #182330; border-radius: 12px; padding: 1em 1.2em; }
.wb-side h3 { margin: 0 0 0.6em; font-size: 1.1em; color: #8b9bb0; text-transform: uppercase; letter-spacing: 0.04em; }
.wb-side h3 + * { margin-bottom: 0.4em; }
.wb-side :deep(.alarm) { background: #3a1c22; border-color: #ff5a5a; color: #e8eef5; }
.wb-side :deep(.alarm.acked) { background: #3d3216; border-color: #f0b429; }
.wb-side :deep(.alarm .muted) { color: #a9b6c6; }
.wb-side :deep(.alarm.compact) { padding: 0.45em 0.8em; margin-bottom: 0.4em; }
.wb-side :deep(.alarm-line) { display: grid; grid-template-columns: auto 1fr auto; gap: 0.7em; align-items: baseline; }
.wb-side :deep(.alarm-what) { color: #f2c4c4; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.wb-side :deep(.alarm.acked .alarm-what) { color: #f0d9a0; }
.wb-side :deep(.alarm-since) { color: #a9b6c6; font-variant-numeric: tabular-nums; white-space: nowrap; }
.wb-side :deep(.alarm-more) { color: #ff8f8f; margin: 0.2em 0 0.8em; }
.wb-side :deep(p.muted) { color: #a9b6c6; }
.wb-side :deep(button) { background: transparent; color: #7fb0ff; border: 1px solid #4c8dff; border-radius: 6px; padding: 0.3em 0.8em; }
.wb-none { color: #6fdc9f; font-size: 1.2em; margin: 0.2em 0 1.2em; }
.wb-side h3:nth-of-type(2) { margin-top: 1.2em; }
.wb-week { width: 100%; height: auto; max-height: 17vh; }
.wb-tiles.dense { grid-template-columns: repeat(auto-fill, minmax(6.2em, 1fr)); gap: 0.3em; }
.wb-tiles.dense .tile { min-height: 0; height: 2em; justify-content: center; padding: 0 0.45em; border-left-width: 4px; }
.wb-tiles.dense .tile-state { display: none; }
.wb-top { list-style: none; margin: 0 0 1em; padding: 0; }
.wb-top li { display: grid; grid-template-columns: 1.6em 1fr 30% 4.6em; gap: 0.6em; align-items: center; padding: 0.3em 0; }
.top-rank { color: #8b9bb0; font-weight: 700; }
.top-name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.top-name small, .top-val small { display: block; color: #8b9bb0; font-weight: 400; font-size: 0.8em; }
.top-bar { height: 0.6em; background: #233140; border-radius: 4px; overflow: hidden; }
.top-bar i { display: block; height: 100%; background: #4c8dff; border-radius: 4px; }
.top-val { text-align: right; font-variant-numeric: tabular-nums; font-weight: 600; }
.wb-none-small { color: #8b9bb0; }
.wb-top.dense li { padding: 0.15em 0; }
.wb-top.dense small { display: none !important; }
.bar { fill: #2a4a7a; } .bar.today { fill: #4c8dff; } .bar.future { fill: #233140; }
.bar-val { fill: #c8d6e6; font-size: 13px; font-weight: 600; }
.bar-day { fill: #8b9bb0; font-size: 13px; } .bar-day.today { fill: #e8eef5; font-weight: 700; }
.axis { stroke: #2f4054; }
.alarm-dot { fill: #ff5a5a; } .alarm-n { fill: #fff; font-size: 9px; font-weight: 700; }
.wb-note { color: #8b9bb0; font-size: 0.9em; margin: 0.3em 0 0; }
</style>
