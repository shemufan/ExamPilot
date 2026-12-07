import type { WorkspaceRoute } from "../../workspace/routes";

export default {
  path: "/availability",
  name: "availability",
  component: () => import("./AvailabilityView.vue"),
  meta: { label: "可用时间", order: 15 },
} satisfies WorkspaceRoute;
