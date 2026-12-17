<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import AlertBanner from '../components/AlertBanner.vue'
import OverviewView from './OverviewView.vue'

/** Wandanzeige fuer den Monitor im Buero: #/wall?key=<KIOSK_KEY>. Nur lesend, ohne Anmeldung. */
const route = useRoute()
const ready = ref(false)
const clock = ref('')
onMounted(() => {
  const key = String(route.query.key || '')
  if (key) sessionStorage.setItem('kioskKey', key)
  ready.value = true
  const tick = () => { clock.value = new Date().toLocaleString('de-DE', { weekday: 'short', hour: '2-digit', minute: '2-digit' }) }
  tick()
  window.setInterval(tick, 30000)
})
</script>

<template>
  <div v-if="ready" class="wall">
    <div class="wall-head"><strong>Konferenzräume</strong><span class="muted">{{ clock }}</span></div>
    <AlertBanner readonly />
    <OverviewView wall />
  </div>
</template>
