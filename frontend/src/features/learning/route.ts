import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/learning",
  name: "learning",
  component: () => import("./LearningView.vue"),
  meta: { label: "在线学习", order: 35 },
} satisfies WorkspaceRoute;
