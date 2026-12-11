import { createRouter, createWebHistory } from "vue-router";
import { watch } from "vue";
import { mockEnabled } from "../api";
import HealthView from "../views/HealthView.vue";
import WorkspaceHome from "../views/WorkspaceHome.vue";
import { requiresAccount, workspaceRoutes } from "../workspace/routes";
import { useSession } from "../workspace/session";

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

const { checked, user, loadSession } = useSession();

router.beforeEach(async (to) => {
  if (mockEnabled || !requiresAccount(to.path)) return;
  try {
    if (!checked.value) await loadSession();
  } catch {
    // The destination can show its normal network error and retry.
    return;
  }
  if (!user.value) return { path: "/auth", query: { redirect: to.fullPath } };
});

watch(user, (current, previous) => {
  const location = router.currentRoute.value;
  if (!mockEnabled && previous && !current && requiresAccount(location.path)) {
    void router.replace({
      path: "/auth",
      query: { redirect: location.fullPath, expired: "1" },
    });
  }
});
