import type { RouteLocationRaw } from "vue-router";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";

type Schema = components["schemas"];

export const jobDestinations = {
  material_processing: { label: "资料处理", path: "/materials" },
  assessment_generation: { label: "测评生成", path: "/assessment" },
  plan_generation: { label: "计划生成", path: "/plan" },
  replan: { label: "计划调整", path: "/plan" },
  course_question: { label: "资料问答", path: "/tutor" },
} satisfies Record<Schema["JobKind"], { label: string; path: string }>;

export const jobStates: Record<Schema["JobStatus"], string> = {
  pending: "等待处理",
  running: "处理中",
  succeeded: "已完成",
  failed: "处理失败",
  cancelled: "已取消",
};

const stages: Record<Schema["JobStage"], string> = {
  validate: "核对资料",
  parse_pages: "提取正文文字／识别扫描页",
  chunk_embed: "建立原文索引",
  extract_knowledge: "提取知识点",
  validate_sources: "核对来源",
  publish: "保存处理结果",
  load_scope: "读取学习范围",
  retrieve: "查找课程依据",
  generate_questions: "生成题目",
  validate_questions: "检查题目",
  load_snapshot: "读取排程条件",
  generate_tasks: "整理复习任务",
  validate_tasks: "检查任务",
  schedule: "安排复习时间",
  save_draft: "保存计划草案",
  generate_answer: "整理课程回答",
};

const planImpactReasonLabels: Record<string, string> = {
  TASK_PROGRESS_CHANGED: "任务完成进度已更新",
  PLANNING_INPUT_CHANGED: "规划条件已变更",
  MASTERY_CHANGED: "知识点掌握度已更新",
  AVAILABILITY_CHANGED: "可用学习时间已更新",
  COURSE_UPDATED: "课程信息已更新",
  COURSE_DELETED: "课程范围已变更",
  MATERIAL_DELETED: "课程资料已变更",
  KNOWLEDGE_SCOPE_CHANGED: "复习知识范围已调整",
};

const conflictCodeLabels: Record<string, string> = {
  UNKNOWN_TASK: "存在未知任务",
  DUPLICATE_TASK: "存在重复任务",
  MISSING_REQUIRED_TASK: "缺少必做任务",
  INVALID_DURATION: "任务时长不符合要求",
  BEFORE_START: "早于规划起点",
  OUTSIDE_AVAILABILITY: "超出可用学习时段",
  TASK_OVERLAP: "任务时间重叠",
  BUSY_OVERLAP: "与已有日程冲突",
  DAILY_LIMIT_EXCEEDED: "超过每日学习上限",
  EXAM_DEADLINE: "晚于考试时间",
  DEPENDENCY_UNMET: "前置任务顺序未满足",
  FIXED_SLOT_CONFLICT: "固定时段冲突",
  BLOCKED_TASK: "关联资料或课程不可用",
};

const unscheduledReasonLabels: Record<string, string> = {
  SOURCE_UNAVAILABLE: "关联资料不可用",
  COURSE_UNAVAILABLE: "所属课程不可用",
  DEPENDENCY_UNSCHEDULED: "前置任务未排入",
  FIXED_SLOT_CONFLICT: "固定时段冲突",
  NO_CONTIGUOUS_SLOT: "缺少连续可用时段",
  NO_TIME_BEFORE_EXAM: "考前可用时间不足",
  DAILY_LIMIT_REACHED: "已达每日学习上限",
};

const UPPER_CODE_PATTERN = /^[A-Z][A-Z0-9_]+$/;

export function describeJob(job: Schema["Job"]) {
  return job.status === "running"
    ? `${jobStates[job.status]} · ${stages[job.stage]}`
    : jobStates[job.status];
}

export function formatPlanImpactReasons(reasons: readonly string[]): string[] {
  const seen = new Set<string>();
  const formatted: string[] = [];
  for (const raw of reasons) {
    const key = raw.trim();
    if (!key) continue;
    const label =
      planImpactReasonLabels[key] ??
      (UPPER_CODE_PATTERN.test(key) ? "相关学习状态已更新" : key);
    if (!seen.has(label)) {
      seen.add(label);
      formatted.push(label);
    }
  }
  return formatted;
}

export function formatConflictCode(code: string): string {
  return (
    conflictCodeLabels[code] ??
    (UPPER_CODE_PATTERN.test(code) ? "排程冲突" : code)
  );
}

const taskConflicts: Record<string, string> = {
  OVERDUE: "已过原定结束时间",
  EXAM_DEADLINE: "考试时间未设置或原安排超出考试截止时间",
  DEPENDENCY_UNMET: "前置任务未按要求完成或排入",
  COURSE_UNAVAILABLE: "所属课程不可用",
  SOURCE_UNAVAILABLE: "关联知识点或资料不可用",
};

export function formatTaskReasons(reasons: readonly string[]): string {
  return [
    ...new Set(
      reasons.map((code) => taskConflicts[code] ?? formatConflictCode(code)),
    ),
  ].join("、");
}

export function formatUnscheduledReason(code: string): string {
  return (
    unscheduledReasonLabels[code] ??
    (UPPER_CODE_PATTERN.test(code) ? "暂无法排入" : code)
  );
}

export function formatUserError(cause: unknown, fallback: string): string {
  if (cause instanceof ApiError) {
    return cause.message || fallback;
  }
  if (cause instanceof Error && cause.message.trim()) {
    return cause.message;
  }
  return fallback;
}

export function jobResultRoute(
  job: Schema["Job"],
): RouteLocationRaw | undefined {
  if (job.status !== "succeeded") return;
  const course = job.courseIds[0];
  switch (job.result.type) {
    case "material":
      return {
        path: "/learning",
        query: { course, material: job.result.materialId },
      };
    case "assessment":
      return {
        path: "/assessment",
        query: { course, assessment: job.result.assessmentId },
      };
    case "plan_draft":
      return { path: "/plan", query: { draft: job.result.draftId } };
    case "course_question":
      return { path: "/tutor", query: { course, job: job.jobId, answer: "1" } };
  }
}

export function jobStatusRoute(job: Schema["Job"]): RouteLocationRaw {
  return (
    jobResultRoute(job) ?? {
      path: jobDestinations[job.kind].path,
      query: {
        course: job.courseIds.length === 1 ? job.courseIds[0] : undefined,
        job: job.jobId,
      },
    }
  );
}
