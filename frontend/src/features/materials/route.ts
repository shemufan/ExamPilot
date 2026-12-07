import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/materials",
  name: "materials",
  component: () => import("./MaterialsView.vue"),
  meta: { label: "课程资料", order: 20 },
} satisfies WorkspaceRoute;
