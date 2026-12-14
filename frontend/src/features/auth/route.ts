import type { WorkspaceRoute } from "../../workspace/routes";

export default {
  path: "/auth",
  name: "auth",
  component: () => import("./AuthView.vue"),
  meta: { label: "个人中心", order: 5 },
} satisfies WorkspaceRoute;
