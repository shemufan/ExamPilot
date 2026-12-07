import type { RouteRecordSingleView } from "vue-router";

export type WorkspaceRoute = RouteRecordSingleView & {
  meta: { label: string; order: number };
};

export const workspaceRoutes = Object.values(
  import.meta.glob<{ default: WorkspaceRoute }>("../features/*/route.ts", {
    eager: true,
  }),
)
  .map((entry) => entry.default)
  .sort((a, b) => a.meta.order - b.meta.order);
