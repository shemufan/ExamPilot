import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";

type Schema = components["schemas"];

export const CONSENT_DATA_CATEGORIES: Record<
  Schema["ConsentPurpose"],
  readonly Schema["DataCategory"][]
> = {
  ai_learning_v1: [
    "course_text",
    "source_metadata",
    "knowledge_summary",
    "mastery_summary",
    "exam_schedule",
    "availability",
    "task_progress",
    "user_question",
  ],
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
    ai_learning_v1: "AI 智能学习服务",
    material_processing: "课程资料处理（解析与知识点抽取）",
    assessment_generation: "诊断/复测出题",
    plan_generation: "复习计划生成与重规划",
    course_question: "课程资料问答",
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

async function consentPage(status?: Schema["ConsentStatus"], offset = 0) {
  const params = new URLSearchParams({ limit: "100" });
  if (offset) params.set("offset", String(offset));
  if (status) params.set("status", status);
  return apiClient.get<Schema["ConsentList"]>(`/model-consents?${params}`);
}
export async function listConsents(status?: Schema["ConsentStatus"]) {
  const { items, total } = await consentPage(status);
  while (items.length < total) {
    const page = await consentPage(status, items.length);
    if (!page.items.length) break;
    items.push(...page.items);
  }
  return items;
}

export function allActiveConsents() {
  return listConsents("active");
}
export const LONG_TERM = -1;
export const FEATURES = [
  "material_processing",
  "assessment_generation",
  "plan_generation",
  "course_question",
] as const;
export type Feature = (typeof FEATURES)[number];
export function isAccountGrant(item: Schema["ModelConsent"]) {
  return (
    item.status === "active" &&
    !item.courseIds.length &&
    item.expiresAt.startsWith("9999-01-01") &&
    CONSENT_DATA_CATEGORIES[item.purpose]?.every((category) =>
      item.dataCategories.includes(category),
    )
  );
}
export function coversFeature(
  item: Schema["ModelConsent"],
  purpose: Schema["ConsentPurpose"],
) {
  return (
    isAccountGrant(item) &&
    (item.purpose === purpose ||
      (isGlobalConsent(item) &&
        FEATURES.some((feature) => feature === purpose)))
  );
}
export function isGlobalConsent(item: Schema["ModelConsent"]) {
  return item.purpose === "ai_learning_v1" && isAccountGrant(item);
}

export async function listActiveConsentsByPurpose(
  purpose: Schema["ConsentPurpose"],
) {
  const items = await allActiveConsents();
  const now = Date.now();
  return items.filter(
    (item) =>
      item.status === "active" &&
      (item.purpose === purpose || coversFeature(item, purpose)) &&
      Date.parse(item.expiresAt) > now,
  );
}

export function consentCoversCourses(
  item: Schema["ModelConsent"],
  courseIds: string[],
) {
  if (!courseIds.length) return false;
  if (!item.courseIds.length) return isAccountGrant(item);
  if (item.purpose === "plan_generation") {
    return courseIds.every((id) => item.courseIds.includes(id));
  }
  return (
    item.courseIds.length === courseIds.length &&
    courseIds.every((id) => item.courseIds.includes(id))
  );
}

export async function findActiveConsent(
  purpose: Schema["ConsentPurpose"],
  courseIds: string[],
) {
  const items = await listActiveConsentsByPurpose(purpose);
  const global = items.find(isAccountGrant);
  if (global && courseIds.length) return global;
  const exact = items.find(
    (item) =>
      item.courseIds.length === courseIds.length &&
      courseIds.every((id) => item.courseIds.includes(id)),
  );
  if (exact) return exact;
  return items.find((item) => consentCoversCourses(item, courseIds)) ?? null;
}

export async function createConsent(
  purpose: Schema["ConsentPurpose"],
  courseIds: string[],
  expiresInSeconds: number,
  idempotencyKey: string,
) {
  if (purpose === "ai_learning_v1" || expiresInSeconds === LONG_TERM) {
    if (courseIds.length || expiresInSeconds !== LONG_TERM)
      throw new Error("全局授权范围或有效期不正确。");
  } else {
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
      throw new Error("授权须在 60 至 86400 秒之间。");
    }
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

export async function revokeConsent(id: string, purpose?: Feature) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<void>(
    `/model-consents/${encodeURIComponent(id)}${purpose ? "?purpose=" + encodeURIComponent(purpose) : ""}`,
    csrfToken,
  );
}
