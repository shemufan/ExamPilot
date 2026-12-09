import { createRouter, createWebHistory } from "vue-router";
import HealthView from "../views/HealthView.vue";
import WorkspaceHome from "../views/WorkspaceHome.vue";
import { workspaceRoutes } from "../workspace/routes";

export const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition;
    if (to.hash) return { el: to.hash, top: 78 };
    if (to.path !== from.path) return { top: 0 };
  },
  routes: [
    { path: "/", name: "workspace", component: WorkspaceHome },
    { path: "/health", name: "engineering-health", component: HealthView },
    ...workspaceRoutes,
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
