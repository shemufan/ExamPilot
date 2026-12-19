import {
  requestReplan,
  PlanConsentRequired,
} from "../../src/features/plan/api";
import { afterEach, describe, expect, it, vi } from "vitest";
import { loginRequest, loginResponse } from "../fixtures/session";
import type { components } from "../../src/types/api.generated";
import {
  CONSENT_DATA_CATEGORIES,
  consentCoversCourses,
  createConsent,
  findActiveConsent,
  revokeConsent,
} from "../../src/features/consents/data";
import {
  cancelJob,
  confirmDeleteMaterial,
  createKnowledgePoint,
  deleteKnowledgePoint,
  retryJob,
  updateKnowledgePoint,
} from "../../src/features/materials/data";
import { clearSession, loginAccount } from "../../src/workspace/session";

type Schema = components["schemas"];

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("consents and material/knowledge P0 operations", () => {
  it("deletes on the server with the exact revision and CSRF header", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_ops"))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await loginAccount(loginRequest);
    await deleteKnowledgePoint("kp_1", 3);
    const [url, options] = fetchMock.mock.calls[1];
    expect(String(url)).toContain("/api/knowledge-points/kp_1");
    expect(options.method).toBe("DELETE");
    const headers = new Headers(options.headers);
    expect(headers.get("If-Match")).toBe('"3"');
    expect(headers.get("X-CSRF-Token")).toBe("csrf_ops");
  });
  it("enforces fixed dataCategories per purpose and single-course rule for non-plan consents", async () => {
    expect(CONSENT_DATA_CATEGORIES.material_processing).toEqual([
      "course_text",
      "source_metadata",
    ]);
    expect(CONSENT_DATA_CATEGORIES.plan_generation).toEqual([
      "knowledge_summary",
      "mastery_summary",
      "exam_schedule",
      "availability",
      "task_progress",
    ]);

    await expect(
      createConsent("material_processing", ["c1", "c2"], 3600, "idem_1"),
    ).rejects.toThrow(/一门课程/);
  });

  it("sends contract-compliant consent create/revoke, knowledge CRUD, job ops, and material delete", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_ops"))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "consent_01",
            purpose: "material_processing",
            courseIds: ["c1"],
            dataCategories: ["course_text", "source_metadata"],
            status: "active",
            createdAt: "2026-12-07T00:00:00Z",
            expiresAt: "2026-12-08T00:00:00Z",
          } satisfies Schema["ModelConsent"]),
          { status: 201 },
        ),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "kp_manual",
            courseId: "c1",
            title: "手动补充考点",
            chapter: "未分类",
            description: "",
            included: true,
            origin: "manual",
            sources: [],
            eligibleForAssessment: false,
            revision: 1,
          } satisfies Schema["KnowledgePoint"]),
          { status: 201 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            knowledgePoint: {
              id: "kp_manual",
              courseId: "c1",
              title: "手动补充考点",
              chapter: "未分类",
              description: "",
              included: false,
              origin: "manual",
              sources: [],
              eligibleForAssessment: false,
              revision: 2,
            },
            inputRevision: 3,
            planImpact: {
              reviewSuggested: true,
              affectedTaskKeys: [],
              reasons: ["复习范围缩小"],
            },
          } satisfies Schema["KnowledgeMutationResponse"]),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            jobId: "job_retry",
            status: "pending",
            resourceId: "mat_1",
          } satisfies Schema["JobReceipt"]),
          { status: 202 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            jobId: "job_retry",
            kind: "material_processing",
            status: "cancelled",
            stage: "parse_pages",
            attempt: 1,
            resourceId: "mat_1",
            courseIds: ["c1"],
            result: null,
            error: {
              code: "JOB_CANCELLED",
              message: "用户取消",
              details: {},
              retryable: false,
              requestId: "req_1",
            },
            createdAt: "2026-12-07T00:00:00Z",
            updatedAt: "2026-12-07T00:01:00Z",
            cancelRequested: true,
            canRetry: false,
          } satisfies Schema["CancelledJob"]),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            resourceType: "material",
            resourceId: "mat_1",
            deleted: true,
            counts: {
              materials: 1,
              knowledgePoints: 0,
              assessments: 0,
              submissions: 0,
              affectedTasks: 0,
            },
            inputRevision: 4,
            planImpact: {
              reviewSuggested: false,
              affectedTaskKeys: [],
              reasons: [],
            },
          } satisfies Schema["DeleteResponse"]),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await loginAccount(loginRequest);

    const createdConsent = await createConsent(
      "material_processing",
      ["c1"],
      3600,
      "idem_c1",
    );
    expect(createdConsent.id).toBe("consent_01");
    expect(await revokeConsent("consent_01")).toBeUndefined();

    const kp = await createKnowledgePoint("c1", {
      title: "手动补充考点",
      chapter: "未分类",
      description: "",
      included: true,
      sourceChunkIds: [],
      idempotencyKey: "idem_kp1",
    });
    expect(kp.description).toBe("");

    const patched = await updateKnowledgePoint("kp_manual", {
      revision: 1,
      included: false,
    });
    expect(patched.knowledgePoint.included).toBe(false);

    const retried = await retryJob("job_01", "idem_r1");
    expect(retried.jobId).toBe("job_retry");

    const cancelled = await cancelJob("job_retry", "idem_x1");
    expect(cancelled.status).toBe("cancelled");
    expect(cancelled.stage).toBe("parse_pages");

    const deleted = await confirmDeleteMaterial("mat_1", "del_m1", "idem_dm1");
    expect(deleted.deleted).toBe(true);
    const deleteHeaders = fetchMock.mock.calls[7][1].headers as Headers;
    expect(deleteHeaders.get("X-Delete-Token")).toBe("del_m1");
    expect(deleteHeaders.get("Idempotency-Key")).toBe("idem_dm1");
  });

  it("keeps feature grants separate when a previously bundled purpose is revoked", async () => {
    const item = {
      id: "only-plan",
      purpose: "plan_generation",
      courseIds: [],
      dataCategories: CONSENT_DATA_CATEGORIES.plan_generation,
      status: "active",
      expiresAt: "9999-01-01T00:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_ops"))
      .mockResolvedValueOnce(Response.json({ items: [item], total: 1 }))
      .mockResolvedValueOnce(Response.json({ items: [item], total: 1 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await loginAccount(loginRequest);
    expect(
      (await findActiveConsent("plan_generation", ["new", "java"]))?.id,
    ).toBe("only-plan");
    expect(await findActiveConsent("course_question", ["java"])).toBeNull();
    await revokeConsent("only-plan", "plan_generation");
    expect(fetchMock.mock.calls[3][0]).toBe(
      "/api/model-consents/only-plan?purpose=plan_generation",
    );
  });
  it("uses one account grant for current and future courses across all four purposes", async () => {
    const grant = {
      purpose: "ai_learning_v1",
      id: "account",
      courseIds: [],
      status: "active",
      expiresAt: "9999-01-01T00:00:00Z",
      dataCategories: CONSENT_DATA_CATEGORIES.ai_learning_v1,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ items: [grant], total: 1 })),
    );
    for (const purpose of [
      "plan_generation",
      "assessment_generation",
      "material_processing",
      "course_question",
    ] as const) {
      expect((await findActiveConsent(purpose, ["new-course"]))?.id).toBe(
        "account",
      );
    }
    expect((await findActiveConsent("plan_generation", ["a", "b"]))?.id).toBe(
      "account",
    );
    grant.status = "revoked";
    expect(await findActiveConsent("plan_generation", ["a"])).toBeNull();
  });

  it("waits for all pages before replanning and distinguishes missing grants from read failures", async () => {
    const grant = {
      purpose: "plan_generation",
      id: "existing",
      courseIds: ["java"],
      status: "active",
      expiresAt: "9999-01-01T00:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(loginResponse("csrf_ops"))
      .mockResolvedValueOnce(
        Response.json({
          items: [{ ...grant, courseIds: ["other"] }],
          total: 2,
        }),
      )
      .mockResolvedValueOnce(Response.json({ items: [grant], total: 2 }))
      .mockResolvedValueOnce(Response.json({ jobId: "job" }))
      .mockResolvedValueOnce(Response.json({ items: [], total: 0 }))
      .mockRejectedValueOnce(new Error("offline"));
    vi.stubGlobal("fetch", fetchMock);
    await loginAccount(loginRequest);
    const submit = () => requestReplan(["java"], "version", "key");
    await expect(submit()).resolves.toMatchObject({ jobId: "job" });
    expect(String(fetchMock.mock.calls[2][0])).toContain("offset=1");
    expect(JSON.parse(fetchMock.mock.calls[3][1].body).consentId).toBe(
      "existing",
    );
    await expect(submit()).rejects.toBeInstanceOf(PlanConsentRequired);
    await expect(submit()).rejects.not.toBeInstanceOf(PlanConsentRequired);
    expect(fetchMock).toHaveBeenCalledTimes(6);
  });

  it("matches multi-course plan_generation consents for any non-empty subset while rejecting uncovered courses", async () => {
    const activePlanConsent = {
      id: "consent_plan_multi",
      purpose: "plan_generation" as const,
      courseIds: ["c1", "c2", "c3"],
      dataCategories: [...CONSENT_DATA_CATEGORIES.plan_generation],
      status: "active" as const,
      createdAt: "2026-12-07T00:00:00Z",
      expiresAt: "2099-12-08T00:00:00Z",
    };

    expect(consentCoversCourses(activePlanConsent, ["c1"])).toBe(true);
    expect(consentCoversCourses(activePlanConsent, ["c1", "c3"])).toBe(true);
    expect(consentCoversCourses(activePlanConsent, ["c1", "c2", "c3"])).toBe(
      true,
    );
    expect(consentCoversCourses(activePlanConsent, ["c1", "c4"])).toBe(false);
    expect(consentCoversCourses(activePlanConsent, [])).toBe(false);

    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            items: [activePlanConsent],
            total: 1,
          }),
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const single = await findActiveConsent("plan_generation", ["c1"]);
    const subset = await findActiveConsent("plan_generation", ["c2", "c3"]);
    const uncovered = await findActiveConsent("plan_generation", ["c1", "c4"]);
    expect(single?.id).toBe("consent_plan_multi");
    expect(subset?.id).toBe("consent_plan_multi");
    expect(uncovered).toBeNull();
  });
});
