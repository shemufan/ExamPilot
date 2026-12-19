import type { components } from "../../types/api.generated";

type Schema = components["schemas"];

export type CourseWithExam = {
  id: string;
  name: string;
  examAt: string | null;
};

export type TaskVisualTone =
  | "focus"
  | "review"
  | "practice"
  | "diagnostic"
  | "conflict"
  | "completed";

export function isCourseExamExpired(
  course: Pick<CourseWithExam, "examAt">,
  now = Date.now(),
): boolean {
  if (!course.examAt) return false;
  const examTime = Date.parse(course.examAt);
  return Number.isFinite(examTime) && examTime <= now;
}

export function isCoursePlannable(
  course: Pick<CourseWithExam, "examAt">,
  now = Date.now(),
): boolean {
  if (!course.examAt) return false;
  const examTime = Date.parse(course.examAt);
  return Number.isFinite(examTime) && examTime > now;
}

export function partitionPlanCourses<T extends Pick<CourseWithExam, "examAt">>(
  courses: readonly T[],
  now = Date.now(),
): { plannable: T[]; expired: T[]; unscheduled: T[] } {
  const plannable: T[] = [];
  const expired: T[] = [];
  const unscheduled: T[] = [];
  for (const course of courses) {
    if (!course.examAt) {
      unscheduled.push(course);
    } else if (isCourseExamExpired(course, now)) {
      expired.push(course);
    } else {
      plannable.push(course);
    }
  }
  return { plannable, expired, unscheduled };
}

export function taskVisualTone(task: {
  kind?: Schema["TaskKind"];
  priority?: number;
  done: boolean;
  executionState?: Schema["ExecutionState"];
}): TaskVisualTone {
  if (task.done) return "completed";
  if (
    task.executionState === "needs_adjustment" ||
    task.executionState === "unavailable"
  ) {
    return "conflict";
  }
  if (task.kind === "practice") return "practice";
  if (task.kind === "optional_diagnostic") return "diagnostic";
  if ((task.priority ?? 3) <= 2) return "focus";
  return "review";
}

export function planDisplayName(
  plan: { name?: string | null; versionNumber?: number } | null | undefined,
  fallback = "复习计划",
): string {
  const custom = plan?.name?.trim();
  if (custom) return custom;
  if (plan?.versionNumber) return `V${plan.versionNumber} 复习计划`;
  return fallback;
}

export function defaultPlanNameForCourses(
  courses: ReadonlyArray<Pick<CourseWithExam, "name">>,
): string {
  if (!courses.length) return "自定义复习计划";
  if (courses.length === 1) return `${courses[0].name}专项复习计划`;
  if (courses.length === 2)
    return `${courses[0].name} + ${courses[1].name} 备考计划`;
  return `${courses[0].name}等 ${courses.length} 门课备考计划`;
}

export const PLAN_JOB_STAGE_ORDER = [
  "load_snapshot",
  "generate_tasks",
  "validate_tasks",
  "schedule",
  "save_draft",
] as const;

export type PlanJobStage = (typeof PLAN_JOB_STAGE_ORDER)[number];

type StageEntry = {
  stage: string;
  title: string;
  detail: string;
  done: boolean;
};

// Rebuild from the current server stage so polling, retries and restored chats
// cannot accumulate duplicate rows or leave later stages marked complete.
export function planningHistory(
  previous: readonly StageEntry[],
  stage: string,
  courses: readonly string[],
  instruction?: string,
  finished = false,
): StageEntry[] {
  const order: readonly string[] = PLAN_JOB_STAGE_ORDER;
  const index = order.indexOf(stage);
  const route = previous.find((entry) => entry.stage === "route_intent");
  const steps = index < 0 ? [stage] : order.slice(0, index + 1);
  return [
    ...(route && stage !== "route_intent" ? [{ ...route, done: true }] : []),
    ...steps.map((key) => ({
      stage: key,
      ...describePlanningStage(key, courses, instruction),
      done: finished || key !== stage,
    })),
  ];
}

export function describePlanningStage(
  stage: string,
  courseNames: readonly string[],
  userInstruction?: string,
): { title: string; detail: string } {
  const scopeLabel = courseNames.length ? courseNames.join("、") : "所选课程";
  switch (stage) {
    case "route_intent":
      return {
        title: "AI 意图理解与智能体调度",
        detail:
          "正在分析你的自然语言诉求，自动判断走排程规划、课表数据核对还是资料问答",
      };
    case "course_qa":
      return {
        title: "资料问答智能体检索课件原文",
        detail: `正在检索「${scopeLabel}」的已解析课件片段并生成带页码引用的答复`,
      };
    case "load_snapshot":
      return {
        title: "读取考期、知识点与学情快照",
        detail: `正在汇总「${scopeLabel}」的考试截止时间、掌握度记录与可用学习时段`,
      };
    case "generate_tasks":
      return {
        title: "整理复习任务与依赖关系",
        detail: userInstruction?.trim()
          ? `正在结合你的诉求「${userInstruction.trim().slice(0, 48)}${userInstruction.trim().length > 48 ? "…" : ""}」权衡优先级、时长与先修依赖`
          : "正在根据考期紧迫度与掌握度差距，拆解复习/练习任务并构建依赖关系",
      };
    case "validate_tasks":
      return {
        title: "校验知识覆盖与资料来源完整性",
        detail: "正在核对必做知识点覆盖率、前置依赖无环及资料来源有效性",
      };
    case "schedule":
      return {
        title: "确定性排程引擎求解无冲突日程",
        detail: "正在严格按可用时段、每日学习上限与考前截止时间排入具体时间块",
      };
    case "save_draft":
      return {
        title: "生成可预览草案与变更对比",
        detail: "正在整理排程草案、冲突诊断与策略说明，准备在日历中预览",
      };
    default:
      return {
        title: "处理规划任务",
        detail: `正在为「${scopeLabel}」执行规划流程`,
      };
  }
}

export function buildAssistantPlanSummary(
  draft: Schema["PlanDraft"],
  courseNameMap: Readonly<Record<string, string>>,
): string {
  const name = draft.name?.trim() || "新规划草案";
  const totalTasks = draft.tasks.length;
  const totalMinutes = draft.tasks.reduce(
    (sum, item) => sum + item.estimatedMinutes,
    0,
  );
  const hoursText = (totalMinutes / 60).toFixed(1).replace(/\.0$/, "");
  const practiceCount = draft.tasks.filter(
    (item) => item.kind === "practice",
  ).length;
  const reviewCount = draft.tasks.filter(
    (item) => item.kind === "review",
  ).length;
  const byCourse = new Map<string, { count: number; minutes: number }>();
  for (const task of draft.tasks) {
    const entry = byCourse.get(task.courseId) ?? { count: 0, minutes: 0 };
    entry.count += 1;
    entry.minutes += task.estimatedMinutes;
    byCourse.set(task.courseId, entry);
  }
  const courseLines = Array.from(byCourse.entries()).map(([id, stat]) => {
    const cname = courseNameMap[id] ?? "课程";
    const ch = (stat.minutes / 60).toFixed(1).replace(/\.0$/, "");
    return `- **${cname}**：${stat.count} 项任务，共 ${ch} 小时（${stat.minutes} 分钟）`;
  });

  const sections: string[] = [];
  if (draft.strategySummary?.trim()) {
    sections.push(draft.strategySummary.trim());
  } else {
    sections.push(
      `已为你生成「**${name}**」草案，共排入 **${totalTasks} 项任务**（约 **${hoursText} 小时**，含复习 ${reviewCount} 项、练习 ${practiceCount} 项）。`,
    );
  }

  if (courseLines.length) {
    sections.push(`**本次课程分配**\n${courseLines.join("\n")}`);
  }

  if (draft.feasibility === "feasible") {
    sections.push(
      "所有必做知识点已通过时间窗口与每日上限硬约束校验，你可以直接在左侧日历预览，或点击下方按钮确认执行。",
    );
  } else if (draft.feasibility === "proven_insufficient") {
    sections.push(
      `当前考前可用时长存在缺口（约缺 ${draft.gapMinutes ?? 0} 分钟），有 ${draft.unscheduledTasks.length} 项任务未能排入。建议补充可用学习时段后再重新规划。`,
    );
  } else {
    sections.push(
      `当前有 ${draft.unscheduledTasks.length} 项任务未找到无冲突连续时段，建议在下方查看冲突说明或适当延长单次可用时间窗。`,
    );
  }

  return sections.join("\n\n");
}

export function formatCourseQuestionReply(answer: Schema["CourseQuestion"]): {
  text: string;
  sources: Array<{ materialId: string; fileName: string; page: number }>;
} {
  const sections: string[] = [];
  const seen = new Set<string>();
  const sources: Array<{ materialId: string; fileName: string; page: number }> =
    [];

  for (const part of answer.answerParts) {
    const label =
      part.type === "course_evidence" ? "**课件依据**" : "**通用概念说明**";
    sections.push(`${label}\n${part.text.trim()}`);
    for (const ref of part.sources) {
      if (!ref.valid) continue;
      const key = `${ref.materialId}:${ref.page}`;
      if (seen.has(key)) continue;
      seen.add(key);
      sources.push({
        materialId: ref.materialId,
        fileName: ref.fileName,
        page: ref.page,
      });
    }
  }

  if (answer.limitations.length) {
    sections.push(
      `**补充说明**\n${answer.limitations.map((item) => `- ${item}`).join("\n")}`,
    );
  }

  return {
    text: sections.join("\n\n") || "暂未在当前课程资料中检索到直接依据。",
    sources,
  };
}
