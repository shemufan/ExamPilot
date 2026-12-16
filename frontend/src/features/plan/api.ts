import { canStudy } from "../../workspace/studyLinks";
import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";
import { findActiveConsent } from "../consents/data";

type Schema = components["schemas"];

export function getCurrentPlan() {
  return apiClient.get<Schema["CurrentPlanResponse"]>("/plans/current");
}

export async function listPlanDrafts() {
  return (await apiClient.get<Schema["PlanDraftList"]>("/plan-drafts")).items;
}

export function getPlanDraft(id: string) {
  return apiClient.get<Schema["PlanDraft"]>(
    `/plan-drafts/${encodeURIComponent(id)}`,
  );
}

export async function listPlanVersions() {
  return (await apiClient.get<Schema["PlanVersionList"]>("/plans/versions"))
    .items;
}

export function getPlanVersion(id: string) {
  return apiClient.get<Schema["PlanVersion"]>(
    `/plans/versions/${encodeURIComponent(id)}`,
  );
}

export async function requestInitialPlan(
  courseIds: string[],
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await findActiveConsent("plan_generation", courseIds);
  if (!consent) {
    throw new Error("所选课程尚无有效的计划规划授权，请先前往“模型授权”开通。");
  }
  const payload: Schema["InitialPlanRequest"] = {
    mode: "initial",
    courseIds,
    basePlanVersionId: null,
    consentId: consent.id,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["JobReceipt"]>(
    "/plan-drafts",
    payload,
    csrfToken,
  );
}

export async function requestReplan(
  courseIds: string[],
  basePlanVersionId: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await findActiveConsent("plan_generation", courseIds);
  if (!consent) {
    throw new Error("所选课程尚无有效的计划规划授权，请先前往“模型授权”开通。");
  }
  const payload: Schema["ReplanRequest"] = {
    mode: "replan",
    courseIds,
    basePlanVersionId,
    consentId: consent.id,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["JobReceipt"]>(
    "/plan-drafts",
    payload,
    csrfToken,
  );
}

export async function createManualAdjustmentDraft(
  courseIds: string[],
  basePlanVersionId: string,
  idempotencyKey: string,
  options: Pick<
    Schema["ManualAdjustmentRequest"],
    "adjustmentScope" | "minutesPerPoint"
  > = {},
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["ManualAdjustmentRequest"] = {
    ...options,
    mode: "manual_adjustment",
    courseIds,
    basePlanVersionId,
    consentId: null,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["PlanDraft"]>(
    "/plan-drafts",
    payload,
    csrfToken,
  );
}

export async function patchPlanDraft(
  draftId: string,
  revision: number,
  taskEdits: Schema["TaskEdit"][],
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["PlanDraftPatchRequest"] = {
    revision,
    taskEdits,
    idempotencyKey,
  };
  return apiClient.patchJson<Schema["PlanDraft"]>(
    `/plan-drafts/${encodeURIComponent(draftId)}`,
    payload,
    csrfToken,
  );
}

export async function confirmPlanDraft(
  draftId: string,
  revision: number,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["DraftDecisionRequest"] = { revision, idempotencyKey };
  return apiClient.postJson<Schema["PlanConfirmationResponse"]>(
    `/plan-drafts/${encodeURIComponent(draftId)}/confirm`,
    payload,
    csrfToken,
  );
}

export async function rejectPlanDraft(
  draftId: string,
  revision: number,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["DraftDecisionRequest"] = { revision, idempotencyKey };
  return apiClient.postJson<Schema["DraftRejectionResponse"]>(
    `/plan-drafts/${encodeURIComponent(draftId)}/reject`,
    payload,
    csrfToken,
  );
}

export function buildTaskProgressPayload(
  planVersionId: string,
  task: Pick<
    Schema["StudyTask"],
    | "estimatedMinutes"
    | "progressRevision"
    | "executionState"
    | "status"
    | "undoCompletion"
  > &
    Partial<Pick<Schema["StudyTask"], "executionReasons">>,
  nextStatus: Schema["TaskStatus"],
  idempotencyKey: string,
  inProgressRemainingMinutes?: number,
): Schema["TaskProgressRequest"] {
  if (
    !canStudy(task) &&
    task.status !== "completed" &&
    nextStatus !== "not_started"
  ) {
    throw new Error(
      "非有效状态的未完成任务不能标记为进行中或已完成，请先处理冲突。",
    );
  }
  let remainingMinutes: number;
  if (task.status === "completed" && nextStatus !== "completed") {
    if (!task.undoCompletion || nextStatus !== task.undoCompletion.status)
      throw new Error("该完成记录不可修改，请刷新当前计划。");
    remainingMinutes = task.undoCompletion.remainingMinutes;
  } else if (nextStatus === "completed") {
    remainingMinutes = 0;
  } else if (nextStatus === "not_started") {
    remainingMinutes = task.estimatedMinutes;
  } else {
    const candidate = inProgressRemainingMinutes ?? task.estimatedMinutes;
    if (!Number.isInteger(candidate) || candidate < 1 || candidate > 1440) {
      throw new Error("进行中任务的剩余分钟数须为 1 至 1440 之间的整数。");
    }
    remainingMinutes = candidate;
  }
  return {
    planVersionId,
    progressRevision: task.progressRevision,
    status: nextStatus,
    remainingMinutes,
    idempotencyKey,
  };
}

export async function updateTaskProgress(
  planVersionId: string,
  task: Schema["StudyTask"],
  nextStatus: Schema["TaskStatus"],
  idempotencyKey: string,
  inProgressRemainingMinutes?: number,
) {
  const csrfToken = await ensureCsrfToken();
  const payload = buildTaskProgressPayload(
    planVersionId,
    task,
    nextStatus,
    idempotencyKey,
    inProgressRemainingMinutes,
  );
  return apiClient.patchJson<Schema["TaskProgressResponse"]>(
    `/plans/current/tasks/${encodeURIComponent(task.taskKey)}/progress`,
    payload,
    csrfToken,
  );
}
