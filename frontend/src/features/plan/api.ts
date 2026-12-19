import { canStudy } from "../../workspace/studyLinks";
import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";
import { findActiveConsent } from "../consents/data";

import { planningInstruction } from "../assessment/memory";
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

export class PlanConsentRequired extends Error {
  constructor() {
    super("当前没有覆盖所选课程的计划生成授权。");
  }
}
async function requirePlanningConsent(courseIds: string[]) {
  const consent = await findActiveConsent("plan_generation", courseIds);
  if (!consent) throw new PlanConsentRequired();
  return consent;
}

export async function requestInitialPlan(
  courseIds: string[],
  idempotencyKey: string,
  options: {
    planName?: string;
    userInstruction?: string;
  } = {},
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await requirePlanningConsent(courseIds);
  const planName = options.planName?.trim();
  const userInstruction = planningInstruction(options.userInstruction);
  const payload: Schema["InitialPlanRequest"] = {
    mode: "initial",
    courseIds,
    basePlanVersionId: null,
    consentId: consent.id,
    idempotencyKey,
    ...(planName ? { planName } : {}),
    ...(userInstruction ? { userInstruction } : {}),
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
  options: {
    planName?: string;
    userInstruction?: string;
    scopeMode?: "continue" | "fresh";
  } = {},
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await requirePlanningConsent(courseIds);
  const planName = options.planName?.trim();
  const userInstruction = planningInstruction(options.userInstruction);
  const payload: Schema["ReplanRequest"] = {
    mode: "replan",
    courseIds,
    basePlanVersionId,
    consentId: consent.id,
    idempotencyKey,
    ...(planName ? { planName } : {}),
    ...(userInstruction ? { userInstruction } : {}),
    ...(options.scopeMode ? { scopeMode: options.scopeMode } : {}),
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
    "adjustmentScope" | "minutesPerPoint" | "planName"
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
  planName?: string,
) {
  const csrfToken = await ensureCsrfToken();
  const trimmedName = planName?.trim();
  const payload: Schema["DraftDecisionRequest"] = {
    revision,
    idempotencyKey,
    ...(trimmedName ? { planName: trimmedName } : {}),
  };
  return apiClient.postJson<Schema["PlanConfirmationResponse"]>(
    `/plan-drafts/${encodeURIComponent(draftId)}/confirm`,
    payload,
    csrfToken,
  );
}

export async function renamePlanVersion(versionId: string, name: string) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["PlanVersionPatchRequest"] = { name: name.trim() };
  return apiClient.patchJson<Schema["PlanVersionSummary"]>(
    `/plans/versions/${encodeURIComponent(versionId)}`,
    payload,
    csrfToken,
  );
}

export async function activatePlanVersion(
  versionId: string,
  idempotencyKey: string,
  planName?: string,
) {
  const csrfToken = await ensureCsrfToken();
  const trimmedName = planName?.trim();
  const payload: Schema["PlanVersionActivateRequest"] = {
    idempotencyKey,
    ...(trimmedName ? { planName: trimmedName } : {}),
  };
  return apiClient.postJson<Schema["PlanConfirmationResponse"]>(
    `/plans/versions/${encodeURIComponent(versionId)}/activate`,
    payload,
    csrfToken,
  );
}

export async function routePlanChat(
  courseIds: string[],
  message: string,
  hasActivePlan: boolean,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["PlanChatRouteRequest"] = {
    courseIds,
    message: message.trim(),
    hasActivePlan,
  };
  return apiClient.postJson<Schema["PlanChatRouteResponse"]>(
    "/plans/chat-route",
    payload,
    csrfToken,
  );
}

export function listPlanChatMessages(planVersionId?: string | null) {
  const query = planVersionId
    ? `?planVersionId=${encodeURIComponent(planVersionId)}`
    : "";
  return apiClient.get<Schema["PlanChatHistoryResponse"]>(
    `/plans/chat-messages${query}`,
  );
}

export async function savePlanChatMessage(
  payload: Schema["PlanChatMessageCreateRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["PlanChatMessage"]>(
    "/plans/chat-messages",
    payload,
    csrfToken,
  );
}

export async function clearPlanChatMessages(planVersionId?: string | null) {
  const csrfToken = await ensureCsrfToken();
  const query = planVersionId
    ? `?planVersionId=${encodeURIComponent(planVersionId)}`
    : "";
  return apiClient.delete<void>(`/plans/chat-messages${query}`, csrfToken);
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
