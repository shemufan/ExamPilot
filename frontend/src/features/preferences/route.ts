import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/preferences",
  name: "preferences",
  component: () => import("./PreferencesView.vue"),
  meta: { label: "偏好设置", order: 70 },
} satisfies WorkspaceRoute;
