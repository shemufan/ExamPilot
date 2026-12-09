import { afterEach, describe, expect, it, vi } from "vitest";
import { getCourse, updateCourse } from "../../src/features/courses/api";

vi.mock("../../src/workspace/session", () => ({
  ensureCsrfToken: async () => "csrf_course",
}));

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

  it("updates bulk study scope via API-11 includedKnowledgePointIds and returns planImpact", async () => {
    const response = {
      course: {
        id: "course_01",
        name: "操作系统",
        description: "进程管理与死锁",
        examAt: "2026-12-20T09:00:00Z",
        priority: 4,
        revision: 4,
        diagnosticDecision: "deferred",
      },
      inputRevision: 5,
      planImpact: {
        reviewSuggested: true,
        affectedTaskKeys: ["task_1"],
        reasons: ["已移出部分原计划中的知识点"],
      },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(response)));
    vi.stubGlobal("fetch", fetchMock);

    const payload = {
      revision: 3,
      includedKnowledgePointIds: ["kp_1", "kp_2"],
    };
    expect(await updateCourse("course_01", payload)).toEqual(response);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/courses/course_01",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    );
    expect(
      new Headers(fetchMock.mock.calls[0][1].headers).get("X-CSRF-Token"),
    ).toBe("csrf_course");
  });
});
