import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";

type Schema = components["schemas"];

export const CONSENT_DATA_CATEGORIES: Record<
  Schema["ConsentPurpose"],
  readonly Schema["DataCategory"][]
> = {
  material_processing: ["course_text", "source_metadata"],
  assessment_generation: [
    "course_text",
    "source_metadata",
    "knowledge_summary",
  ],
  plan_generation: [
    "knowledge_summary",
    "mastery_summary",
    "exam_schedule",
    "availability",
    "task_progress",
  ],
  course_question: ["course_text", "source_metadata", "user_question"],
};

export const CONSENT_PURPOSE_LABELS: Record<Schema["ConsentPurpose"], string> =
  {
    material_processing: "课程资料处理（解析与知识点抽取）",
    assessment_generation: "诊断/复测出题",
    plan_generation: "复习计划生成与重规划",
    course_question: "课程资料问答（P1）",
  };

export const CONSENT_CATEGORY_LABELS: Record<Schema["DataCategory"], string> = {
  course_text: "课程讲义正文",
  source_metadata: "资料页码与文件元信息",
  knowledge_summary: "知识点摘要",
  mastery_summary: "掌握度汇总",
  exam_schedule: "考试时间安排",
  availability: "可用学习时间",
  task_progress: "任务完成进度",
  user_question: "用户提问内容",
};

export async function listConsents(status?: Schema["ConsentStatus"]) {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return (await apiClient.get<Schema["ConsentList"]>(`/model-consents${query}`))
    .items;
}

export async function findActiveConsent(
  purpose: Schema["ConsentPurpose"],
  courseIds: string[],
) {
  const items = await listConsents("active");
  const now = Date.now();
  return (
    items.find(
      (item) =>
        item.status === "active" &&
        item.purpose === purpose &&
        Date.parse(item.expiresAt) > now &&
        courseIds.every((id) => item.courseIds.includes(id)),
    ) ?? null
  );
}

export async function createConsent(
  purpose: Schema["ConsentPurpose"],
  courseIds: string[],
  expiresInSeconds: number,
  idempotencyKey: string,
) {
  if (!courseIds.length) {
    throw new Error("请至少选择一门课程。");
  }
  if (purpose !== "plan_generation" && courseIds.length !== 1) {
    throw new Error("非计划规划用途的授权一次只能绑定一门课程。");
  }
  if (
    !Number.isInteger(expiresInSeconds) ||
    expiresInSeconds < 60 ||
    expiresInSeconds > 86400
  ) {
    throw new Error("授权有效期须在 60 至 86400 秒之间。");
  }
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["ConsentCreateRequest"] = {
    purpose,
    courseIds,
    dataCategories: [...CONSENT_DATA_CATEGORIES[purpose]],
    expiresInSeconds,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["ModelConsent"]>(
    "/model-consents",
    payload,
    csrfToken,
  );
}

export async function revokeConsent(id: string) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<void>(
    `/model-consents/${encodeURIComponent(id)}`,
    csrfToken,
  );
}
