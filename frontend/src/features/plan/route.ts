import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/plan",
  name: "plan",
  component: () => import("./PlanView.vue"),
  meta: { label: "复习计划", order: 40 },
} satisfies WorkspaceRoute;
