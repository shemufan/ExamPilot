import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/settings",
  name: "settings",
  component: () => import("./SettingsView.vue"),
  meta: { label: "设置中心", order: 80 },
} satisfies WorkspaceRoute;
