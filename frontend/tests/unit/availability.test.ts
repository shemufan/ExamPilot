import { afterEach, describe, expect, it, vi } from "vitest";
import {
  saveAvailability,
  validateAvailabilityDraft,
} from "../../src/features/availability/data";
import { confirmDeleteCourse } from "../../src/features/courses/api";
import { clearSession, loginAccount } from "../../src/workspace/session";

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("availability validation and course delete contract", () => {
  it("rejects overlapping or midnight-crossing slots and accepts 24:00 end", () => {
    const valid = validateAvailabilityDraft({
      revision: 0,
      timezone: "Asia/Shanghai",
      planningStartAt: "2026-12-08T09:00:00+08:00",
      dailyLimitMinutes: 180,
      weeklySlots: [{ weekday: 1, start: "22:00", end: "24:00" }],
      dateOverrides: [
        { date: "2026-12-10", slots: [], dailyLimitMinutes: null },
      ],
    });
    expect(valid).toEqual([]);

    const invalid = validateAvailabilityDraft({
      revision: 0,
      timezone: "Asia/Shanghai",
      planningStartAt: "2026-12-08T09:00:00+08:00",
      dailyLimitMinutes: 180,
      weeklySlots: [
        { weekday: 1, start: "09:00", end: "11:00" },
        { weekday: 1, start: "10:30", end: "12:00" },
        { weekday: 2, start: "23:00", end: "01:00" },
      ],
      dateOverrides: [
        { date: "2026-12-10", slots: [] },
        { date: "2026-12-10", slots: [] },
      ],
    });
    expect(invalid.some((msg) => msg.includes("重叠"))).toBe(true);
    expect(invalid.some((msg) => msg.includes("跨午夜"))).toBe(true);
    expect(invalid.some((msg) => msg.includes("重复"))).toBe(true);
  });

  it("sends PUT /availability with revision=0 and DELETE /courses with delete token", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: { id: "u1", username: "s1", nickname: "同学", revision: 1 },
            csrfToken: "csrf_avail",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            availability: {
              revision: 1,
              timezone: "Asia/Shanghai",
              planningStartAt: "2026-12-08T09:00:00+08:00",
              dailyLimitMinutes: 180,
              weeklySlots: [],
              dateOverrides: [],
            },
            inputRevision: 2,
            planImpact: {
              reviewSuggested: false,
              affectedTaskKeys: [],
              reasons: [],
            },
          }),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            resourceType: "course",
            resourceId: "course_01",
            deleted: true,
            counts: {
              materials: 1,
              knowledgePoints: 2,
              assessments: 0,
              submissions: 0,
              affectedTasks: 1,
            },
            inputRevision: 3,
            planImpact: {
              reviewSuggested: true,
              affectedTaskKeys: ["t1"],
              reasons: ["课程已删除"],
            },
          }),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await loginAccount({ username: "s1", password: "Password123!" });
    const saved = await saveAvailability({
      revision: 0,
      timezone: "Asia/Shanghai",
      planningStartAt: "2026-12-08T09:00:00+08:00",
      dailyLimitMinutes: 180,
      weeklySlots: [],
      dateOverrides: [],
    });
    expect(saved.availability.revision).toBe(1);

    const deleted = await confirmDeleteCourse(
      "course_01",
      "del_01",
      "idem_del",
    );
    expect(deleted.deleted).toBe(true);
    const deleteHeaders = fetchMock.mock.calls[2][1].headers as Headers;
    expect(deleteHeaders.get("X-CSRF-Token")).toBe("csrf_avail");
    expect(deleteHeaders.get("X-Delete-Token")).toBe("del_01");
    expect(deleteHeaders.get("Idempotency-Key")).toBe("idem_del");
  });
});
