import { afterEach, describe, expect, it, vi } from "vitest";
import { loginRequest, loginResponse } from "../fixtures/session";
import type { components } from "../../src/types/api.generated";
import { ApiError } from "../../src/api/errors";
import {
  confirmDeleteSubmission,
  previewDeleteSubmission,
  retakeAssessment,
  saveSelfAssessment,
  submitQuestionFeedback,
} from "../../src/features/assessment/api";
import {
  buildTaskProgressPayload,
  confirmPlanDraft,
  createManualAdjustmentDraft,
} from "../../src/features/plan/api";
import { clearSession, loginAccount } from "../../src/workspace/session";

type Schema = components["schemas"];

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("assessment and plan real API write contracts", () => {
  it("enforces TaskProgressRequest status/remainingMinutes and blocks invalid executionState", () => {
    const validTask = {
      estimatedMinutes: 60,
      progressRevision: 2,
      executionState: "valid" as const,
      status: "not_started" as const,
    };
    expect(
      buildTaskProgressPayload("v1", validTask, "completed", "k1"),
    ).toEqual({
      planVersionId: "v1",
      progressRevision: 2,
      status: "completed",
      remainingMinutes: 0,
      idempotencyKey: "k1",
    });
    expect(
      buildTaskProgressPayload("v1", validTask, "in_progress", "k2", 35),
    ).toEqual({
      planVersionId: "v1",
      progressRevision: 2,
      status: "in_progress",
      remainingMinutes: 35,
      idempotencyKey: "k2",
    });

    const done = { ...validTask, status: "completed" as const };
    expect(() =>
      buildTaskProgressPayload("v1", done, "not_started", "k4"),
    ).toThrow(/不可修改/);
    expect(
      buildTaskProgressPayload(
        "v1",
        {
          ...done,
          undoCompletion: { status: "in_progress", remainingMinutes: 13 },
        },
        "in_progress",
        "k5",
      ),
    ).toMatchObject({
      status: "in_progress",
      remainingMinutes: 13,
      progressRevision: 2,
    });
    expect(
      buildTaskProgressPayload(
        "v1",
        {
          ...done,
          undoCompletion: { status: "not_started", remainingMinutes: 60 },
        },
        "not_started",
        "k6",
      ),
    ).toMatchObject({ status: "not_started", remainingMinutes: 60 });
    const overdueTask = {
      ...validTask,
      executionState: "needs_adjustment" as const,
      executionReasons: ["OVERDUE"],
    };
    expect(
      buildTaskProgressPayload("v1", overdueTask, "completed", "k_overdue"),
    ).toMatchObject({ status: "completed", remainingMinutes: 0 });
    const blockedPrereq = {
      ...validTask,
      executionState: "needs_adjustment" as const,
      executionReasons: ["PREREQUISITE_NOT_COMPLETED"],
    };
    expect(() =>
      buildTaskProgressPayload("v1", blockedPrereq, "completed", "k_prereq"),
    ).toThrow(/非有效状态/);
    const blockedTask = {
      ...validTask,
      executionState: "unavailable" as const,
    };
    expect(() =>
      buildTaskProgressPayload("v1", blockedTask, "completed", "k3"),
    ).toThrow(/非有效状态/);
  });

  it("supports manual_adjustment (sync 201), preserves 409 STALE_DRAFT, and handles self-assessment + feedback", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_loop"))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            draftId: "draft_01",
            mode: "manual_adjustment",
            revision: 1,
            inputRevision: 2,
            basePlanVersionId: "ver_1",
            status: "draft",
            feasibility: "feasible",
            canConfirm: true,
            stale: false,
            courseIds: ["c1"],
            createdAt: "2026-12-07T00:00:00Z",
            tasks: [],
            unscheduledTasks: [],
            conflicts: [],
            gapMinutes: null,
            diff: [],
          } satisfies Schema["PlanDraft"]),
          { status: 201 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: "STALE_DRAFT",
              message: "计划输入已变更，请重新生成草案。",
              details: { currentInputRevision: 5 },
              retryable: false,
              requestId: "req_stale",
            },
          } satisfies Schema["ErrorResponse"]),
          { status: 409 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            mastery: {
              knowledgePointId: "kp_1",
              measuredScore: null,
              sampleCount: 0,
              measuredAt: null,
              selfAssessment: 80,
              selfAssessedAt: "2026-12-07T01:00:00Z",
              planningBasis: "self_assessment",
              planningScore: 80,
              revision: 1,
            },
            inputRevision: 3,
            planImpact: {
              reviewSuggested: true,
              affectedTaskKeys: [],
              reasons: ["掌握度变化"],
            },
          } satisfies Schema["MasteryMutationResponse"]),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            feedbackId: "fb_1",
            questionId: "q_1",
            validity: "pending_review",
            result: {
              assessmentId: "a_1",
              submissionId: "s_1",
              score: null,
              validQuestionCount: 0,
              correctCount: 0,
              submittedAt: "2026-12-07T01:00:00Z",
              masteryUpdates: [],
              planImpact: {
                reviewSuggested: false,
                affectedTaskKeys: [],
                reasons: [],
              },
              questionResults: [
                {
                  questionId: "q_1",
                  knowledgePointId: "kp_1",
                  selectedOptionId: "A",
                  correctOptionId: "B",
                  isCorrect: null,
                  validity: "pending_review",
                  explanation: "复核中",
                  sources: [],
                },
              ],
            },
          } satisfies Schema["QuestionFeedbackResponse"]),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await loginAccount(loginRequest);

    const manual = await createManualAdjustmentDraft(["c1"], "ver_1", "k_m1", {
      adjustmentScope: "overdue",
    });
    expect(manual.mode).toBe("manual_adjustment");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toMatchObject(
      {
        mode: "manual_adjustment",
        consentId: null,
        adjustmentScope: "overdue",
      },
    );

    try {
      await confirmPlanDraft("draft_01", 1, "k_c1");
      expect.unreachable("Expected 409 STALE_DRAFT");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err).toMatchObject({
        status: 409,
        code: "STALE_DRAFT",
        details: { currentInputRevision: 5 },
      });
    }

    const masteryRes = await saveSelfAssessment("kp_1", 0, 80);
    expect(masteryRes.mastery.selfAssessment).toBe(80);

    const fbRes = await submitQuestionFeedback(
      "a_1",
      "q_1",
      "选项歧义",
      "k_f1",
    );
    expect(fbRes.result.questionResults[0].isCorrect).toBeNull();
  });

  it.each([true, false])(
    "handles submission deletion with reviewSuggested=%s (API-57 / API-58)",
    async (reviewSuggested) => {
      const counts = {
        materials: 0,
        knowledgePoints: 0,
        assessments: 0,
        submissions: 1,
        affectedTasks: 0,
      } satisfies Schema["DeleteCounts"];
      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(loginResponse("csrf_del"))
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              resourceType: "submission",
              resourceId: "sub_1",
              deleteToken: "del_tok_1",
              expiresAt: "2026-12-09T09:30:00Z",
              counts,
              affectedTaskKeys: [],
              warnings: ["删除答卷会重新计算关联知识点的测验指标。"],
            } satisfies Schema["DeletePreview"]),
          ),
        )
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              deleted: true,
              resourceType: "submission",
              resourceId: "sub_1",
              counts,
              inputRevision: reviewSuggested ? 3 : 2,
              planImpact: {
                reviewSuggested,
                affectedTaskKeys: [],
                reasons: reviewSuggested ? ["MASTERY_CHANGED"] : [],
              },
            } satisfies Schema["DeleteResponse"]),
          ),
        );
      vi.stubGlobal("fetch", fetchMock);

      await loginAccount(loginRequest);

      const preview = await previewDeleteSubmission("assess_1", "sub_1");
      expect(preview.deleteToken).toBe("del_tok_1");
      expect(preview.counts.submissions).toBe(1);
      expect(preview.counts.affectedTasks).toBe(0);
      expect(preview.affectedTaskKeys).toEqual([]);
      expect(fetchMock.mock.calls[1][0]).toBe(
        "/api/assessments/assess_1/submissions/sub_1/delete-preview",
      );

      const res = await confirmDeleteSubmission(
        "assess_1",
        "sub_1",
        preview.deleteToken,
        "idem_del_1",
      );
      expect(res.deleted).toBe(true);
      expect(res.counts).toEqual(preview.counts);
      expect(res.inputRevision).toBe(reviewSuggested ? 3 : 2);
      expect(res.planImpact).toEqual({
        reviewSuggested,
        affectedTaskKeys: [],
        reasons: reviewSuggested ? ["MASTERY_CHANGED"] : [],
      });
      expect(fetchMock.mock.calls[2][1].method).toBe("DELETE");
      expect(fetchMock.mock.calls[2][0]).toBe(
        "/api/assessments/assess_1/submissions/sub_1",
      );
      const deleteHeaders = new Headers(fetchMock.mock.calls[2][1].headers);
      expect(deleteHeaders.get("X-CSRF-Token")).toBe("csrf_del");
      expect(deleteHeaders.get("X-Delete-Token")).toBe("del_tok_1");
      expect(deleteHeaders.get("Idempotency-Key")).toBe("idem_del_1");
    },
  );

  it("starts a fresh paper for the original assessment and forwards CSRF", async () => {
    const paper = {
      id: "attempt_02",
      courseId: "os",
      kind: "retest",
      status: "ready",
      questionCount: 10,
      submissionId: null,
      createdAt: "2026-12-01T09:00:00Z",
    } satisfies Schema["AssessmentSummary"];
    const transport = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_retake"))
      .mockResolvedValueOnce(Response.json(paper));
    vi.stubGlobal("fetch", transport);
    await loginAccount(loginRequest);
    expect(await retakeAssessment("paper_01", "attempt_key")).toEqual(paper);
    const [url, init] = transport.mock.calls[1];
    expect(url).toBe("/api/assessments/paper_01/retakes");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("csrf_retake");
    expect(JSON.parse(init.body)).toEqual({ idempotencyKey: "attempt_key" });
  });
});
