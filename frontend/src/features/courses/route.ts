import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/courses",
  name: "courses",
  component: () => import("./CoursesView.vue"),
  meta: { label: "课程与考试", order: 10 },
} satisfies WorkspaceRoute;
