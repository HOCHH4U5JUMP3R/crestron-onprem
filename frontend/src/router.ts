import { createRouter, createWebHashHistory } from 'vue-router'
import LoginView from './views/LoginView.vue'
import OverviewView from './views/OverviewView.vue'
import RoomsView from './views/RoomsView.vue'
import DevicesView from './views/DevicesView.vue'
import DeviceView from './views/DeviceView.vue'
import InventoryView from './views/InventoryView.vue'
import AnalyticsView from './views/AnalyticsView.vue'
import UsersView from './views/UsersView.vue'
import RoomView from './views/RoomView.vue'
import AlertsView from './views/AlertsView.vue'
import WallView from './views/WallView.vue'
import SettingsView from './views/SettingsView.vue'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/overview' },
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/overview', component: OverviewView },
    { path: '/alerts', component: AlertsView },
    { path: '/settings', component: SettingsView },
    { path: '/wall', component: WallView, meta: { public: true } },
    { path: '/rooms', component: RoomsView },
    { path: '/room/:id', component: RoomView, props: true },
    { path: '/devices', component: DevicesView },
    { path: '/devices/:id', component: DeviceView, props: true },
    { path: '/inventory', component: InventoryView },
    { path: '/analytics', component: AnalyticsView },
    { path: '/users', component: UsersView },
  ],
})
