import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/assessment",
  name: "assessment",
  component: () => import("./AssessmentView.vue"),
  meta: { label: "诊断测评", order: 30 },
} satisfies WorkspaceRoute;
