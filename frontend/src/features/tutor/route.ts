import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/tutor",
  name: "tutor",
  component: () => import("./TutorView.vue"),
  meta: { label: "资料问答", order: 60 },
} satisfies WorkspaceRoute;
