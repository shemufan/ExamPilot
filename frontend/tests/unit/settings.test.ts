import { describe, it, expect } from "vitest";
import {
  navigationGroups,
  settingsSections,
} from "../../src/workspace/navigation";
import {
  workspaceRoutes,
  requiresAccount,
  accountReturnPath,
} from "../../src/workspace/routes";
import {
  authorizedCourses,
  weeklyMinutes,
} from "../../src/features/settings/summary";
describe("设置中心", () => {
  it("每个入口只出现一次，保留设置子页的访问权限", () => {
    const links = [
      ...navigationGroups.flatMap((group) => group.paths),
      ...settingsSections.map((s) => s.path),
      "/tutor", // 浮动助手与旧链接入口
      "/auth",
      "/settings",
    ];
    expect(links.sort()).toEqual(
      ["/", ...workspaceRoutes.map((route) => route.path)].sort(),
    );
    expect(settingsSections.map((s) => requiresAccount(s.path))).toEqual([
      true,
      true,
      false,
    ]);
    expect(requiresAccount("/settings")).toBe(false);
    expect(accountReturnPath("/availability?from=settings")).toBe(
      "/availability?from=settings",
    );
  });
  it("按星期合计多个时段，支持结束于午夜", () => {
    expect(
      weeklyMinutes([
        { weekday: 1, start: "19:00", end: "21:30" },
        { weekday: 7, start: "08:00", end: "09:00" },
        { weekday: 7, start: "23:00", end: "24:00" },
      ]),
    ).toEqual([150, 0, 0, 0, 0, 0, 120]);
  });
  it("去重跨用途的课程并排除已到期和已撤销的授权", () => {
    const active = {
      status: "active" as const,
      expiresAt: "2026-12-15T00:00:00Z",
      courseIds: ["a"],
    };
    expect(
      authorizedCourses(
        [
          active,
          { ...active, courseIds: ["a", "b"] },
          { ...active, courseIds: ["c"], status: "revoked" },
          { ...active, courseIds: ["d"], expiresAt: "2026-12-14T00:00:00Z" },
        ],
        Date.parse("2026-12-14T00:00:00Z"),
      ),
    ).toBe(2);
  });
});
