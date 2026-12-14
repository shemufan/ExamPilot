import type { WorkspaceRoute } from "../../workspace/routes";
export default {
  path: "/courses",
  name: "courses",
  component: () => import("./CoursesView.vue"),
  meta: { label: "我的课程", order: 10 },
} satisfies WorkspaceRoute;
