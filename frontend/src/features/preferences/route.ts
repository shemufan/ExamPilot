import type { WorkspaceRoute } from "../../workspace/routes";
import PreferencesView from "./PreferencesView.vue";
export default {
  path: "/preferences",
  name: "preferences",
  component: PreferencesView,
  meta: { label: "偏好设置", order: 70 },
} satisfies WorkspaceRoute;
