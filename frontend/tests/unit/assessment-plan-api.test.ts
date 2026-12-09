import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../src/api/errors";
import {
  confirmDeleteSubmission,
  previewDeleteSubmission,
  saveSelfAssessment,
  submitQuestionFeedback,
} from "../../src/features/assessment/api";
import {
  buildTaskProgressPayload,
  confirmPlanDraft,
  createManualAdjustmentDraft,
} from "../../src/features/plan/api";
import { clearSession, loginAccount } from "../../src/workspace/session";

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
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: { id: "u1", username: "s1", nickname: "同学", revision: 1 },
            csrfToken: "csrf_loop",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
        ),
      )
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
          }),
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
          }),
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
          }),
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
          }),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await loginAccount({ username: "s1", password: "Password123!" });

    const manual = await createManualAdjustmentDraft(["c1"], "ver_1", "k_m1");
    expect(manual.mode).toBe("manual_adjustment");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toMatchObject(
      {
        mode: "manual_adjustment",
        consentId: null,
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

  it("supports two-step assessment submission deletion (API-57 / API-58)", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: { id: "u1", username: "s1", nickname: "同学", revision: 1 },
            csrfToken: "csrf_del",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            resourceType: "submission",
            resourceId: "sub_1",
            deleteToken: "del_tok_1",
            expiresAt: "2026-12-09T09:30:00Z",
            counts: {
              materials: 0,
              knowledgePoints: 0,
              assessments: 0,
              affectedTasks: 1,
            },
            warnings: ["已发布计划不会被自动重写。"],
          }),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            deleted: true,
            resourceType: "submission",
            resourceId: "sub_1",
            counts: {
              materials: 0,
              knowledgePoints: 0,
              assessments: 0,
              affectedTasks: 1,
            },
          }),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await loginAccount({ username: "s1", password: "Password123!" });

    const preview = await previewDeleteSubmission("assess_1", "sub_1");
    expect(preview.deleteToken).toBe("del_tok_1");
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
    expect(fetchMock.mock.calls[2][0]).toBe(
      "/api/assessments/assess_1/submissions/sub_1",
    );
    const deleteHeaders = new Headers(fetchMock.mock.calls[2][1].headers);
    expect(deleteHeaders.get("X-CSRF-Token")).toBe("csrf_del");
    expect(deleteHeaders.get("X-Delete-Token")).toBe("del_tok_1");
    expect(deleteHeaders.get("Idempotency-Key")).toBe("idem_del_1");
  });
});
