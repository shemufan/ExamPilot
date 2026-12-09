import { afterEach, describe, expect, it, vi } from "vitest";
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

  it("loads published course question answer via API-52", async () => {
    const answer = {
      id: "cq_01",
      courseId: "course_01",
      question: "什么是进程同步？",
      answerParts: [
        {
          type: "course_evidence",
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
      ],
      limitations: [],
      createdAt: "2026-12-09T03:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(answer)));
    vi.stubGlobal("fetch", fetchMock);

    expect(await getCourseQuestion("cq_01")).toEqual(answer);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/course-questions/cq_01",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  });
});
