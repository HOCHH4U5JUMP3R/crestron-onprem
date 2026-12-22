import { ref, watch } from 'vue'

/** Gewaehlter Standort/Gebaeude fuer Uebersicht, Alarme und Auswertung. null = alle. */
function stored(): number | null {
  try { const v = localStorage.getItem('scope'); return v ? Number(v) : null } catch { return null }
}
export const scope = ref<number | null>(stored())
let kiosk = false

watch(scope, (v) => {
  if (kiosk) return
  try { v == null ? localStorage.removeItem('scope') : localStorage.setItem('scope', String(v)) } catch { /* privat */ }
})

/** Wandanzeige: Standort kommt aus der Adresse und wird nicht gespeichert. */
export function setKioskScope(id: number | null) {
  kiosk = true
  scope.value = id
}

/** Haengt den Standortfilter an eine API-Adresse an. */
export function withScope(path: string): string {
  if (scope.value == null) return path
  return `${path}${path.includes('?') ? '&' : '?'}location=${scope.value}`
}
