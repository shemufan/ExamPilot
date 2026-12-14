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

export function requiresAccount(path: string) {
  return (
    path !== "/settings" &&
    path !== "/auth" &&
    path !== "/preferences" &&
    workspaceRoutes.some((route) => route.path === path)
  );
}

export function accountReturnPath(value: unknown): string | undefined {
  if (typeof value !== "string" || value.includes("\\")) return;
  if (requiresAccount(value.split(/[?#]/, 1)[0])) return value;
}
