import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/progress",
  name: "progress",
  component: () => import("./ProgressView.vue"),
  meta: { label: "学习进度", order: 50 },
} satisfies WorkspaceRoute;
