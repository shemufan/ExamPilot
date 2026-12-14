import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/tutor",
  name: "tutor",
  component: () => import("./TutorView.vue"),
  meta: { label: "AI 答疑", order: 60 },
} satisfies WorkspaceRoute;
