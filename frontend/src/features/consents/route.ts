import type { WorkspaceRoute } from "../../workspace/routes";

export default {
  path: "/consents",
  name: "consents",
  component: () => import("./ConsentsView.vue"),
  meta: { label: "模型授权", order: 18 },
} satisfies WorkspaceRoute;
