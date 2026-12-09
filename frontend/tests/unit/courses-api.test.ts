import { afterEach, describe, expect, it, vi } from "vitest";
import { getCourse } from "../../src/features/courses/api";

afterEach(() => vi.unstubAllGlobals());

describe("courses detail contract", () => {
  it("loads latest course detail and revision via API-10", async () => {
    const course = {
      id: "course_01",
      name: "操作系统",
      description: "进程管理与死锁",
      examAt: "2026-12-20T09:00:00Z",
      priority: 4,
      revision: 3,
      diagnosticDecision: "deferred",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(course)));
    vi.stubGlobal("fetch", fetchMock);

    expect(await getCourse("course_01")).toEqual(course);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/courses/course_01",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  });
});
