import { afterEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../src/types/api.generated";
import {
  createCourseQuestion,
  getCourseQuestion,
} from "../../src/features/tutor/api";

vi.mock("../../src/workspace/session", () => ({
  ensureCsrfToken: async () => "csrf_qa",
}));

afterEach(() => vi.unstubAllGlobals());

describe("course questions contract (API-51/52)", () => {
  it("submits course question with consentId, idempotencyKey, and CSRF token", async () => {
    const receipt = {
      jobId: "job_qa_1",
      status: "pending",
      resourceId: "cq_01",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(receipt), { status: 202 }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const payload = {
      question: "什么是进程同步？",
      consentId: "consent_qa_1",
      idempotencyKey: "idem_qa_1",
    };
    expect(await createCourseQuestion("course_01", payload)).toEqual(receipt);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/courses/course_01/questions",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(payload),
      }),
    );
    expect(
      new Headers(fetchMock.mock.calls[0][1].headers).get("X-CSRF-Token"),
    ).toBe("csrf_qa");
  });

  it.each([
    { label: "omitted", highlights: undefined },
    { label: "empty", highlights: [] },
    { label: "present", highlights: ["信号量"] },
  ])(
    "preserves API-52 evidence and explanation with $label highlights",
    async ({ highlights }) => {
      const optional = highlights === undefined ? {} : { highlights };
      const answer = {
        id: "cq_01",
        courseId: "course_01",
        question: "什么是进程同步？",
        answerParts: [
          {
            type: "course_evidence",
            ...optional,
            text: "讲义指出信号量用于协调临界区互斥访问。",
            sources: [
              {
                chunkId: "chunk_1",
                materialId: "mat_1",
                fileName: "os.pdf",
                page: 12,
                valid: true,
              },
            ],
          },
          {
            type: "general_explanation",
            text: "信号量可用于进程同步。",
            sources: [],
            ...optional,
          },
        ],
        limitations: [],
        createdAt: "2026-12-09T03:00:00Z",
      } satisfies components["schemas"]["CourseQuestion"];
      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(new Response(JSON.stringify(answer)));
      vi.stubGlobal("fetch", fetchMock);

      expect(await getCourseQuestion("cq_01")).toStrictEqual(answer);
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/course-questions/cq_01",
        expect.objectContaining({ credentials: "same-origin" }),
      );
    },
  );
});
