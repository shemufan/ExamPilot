import type { components } from "../../types/api.generated";
import { planDisplayName } from "./courseScope";

type Schema = components["schemas"];

export type SwitchGuardActionKind =
  | "switch_auto"
  | "switch_fresh_plan"
  | "switch_plan_mode"
  | "add_missing_courses"
  | "activate_preview"
  | "force_continue_send";

export interface SwitchGuardAction {
  label: string;
  kind: SwitchGuardActionKind;
  primary?: boolean;
  missingCourseIds?: string[];
  previewVersionId?: string;
}

export interface SwitchGuardResult {
  code:
    | "plan_mode_on_question"
    | "continue_on_all_completed"
    | "continue_missing_courses"
    | "continue_while_previewing"
    | "qa_mode_on_plan_request";
  title: string;
  message: string;
  actions: SwitchGuardAction[];
}

export interface ProactiveSwitchRisk {
  message: string;
  actionLabel: string;
  actionKind: "switch_fresh_only" | "add_missing_courses_only";
  missingCourseIds?: string[];
}

const EXPLICIT_PLAN_COMMAND_RE =
  /(排程|排课|生成.{0,10}计划|制定.{0,10}计划|新建.{0,10}计划|重排|重新安排|重新规划|调整.{0,6}(排程|时间|课表|计划)|顺延|放(在|到)(周末|晚上|上午|下午)|每天.{0,4}(小时|分钟)|帮我安排.{0,12}(复习|练题|任务|课表|这周|本周)|开启.{0,6}(新|二)轮.{0,6}(计划|排程))/;

const GREETING_RE =
  /^(你好|您好|hi|hello|hey|早上好|上午好|下午好|晚上好|在吗|谢谢|感谢|你是谁|你能做什么|帮帮我)[！!。,.？?]*$/i;

const NON_PLAN_QUESTION_RE =
  /(建议吗|有什么建议|给.{0,8}建议|怎么复习|如何复习|怎么学|如何准备|有没有|是不是|只有.{0,8}吗|多少|什么是|为什么|解释|区别|概念|课件.{0,6}(讲|包含|有)|第[一二三四五六七八九十\d]+章|进度如何|有哪些|剩多少|[？?]$)/;

export function isPlanAllCompleted(
  plan: Schema["PlanVersion"] | null | undefined,
): boolean {
  return Boolean(
    plan &&
      plan.tasks.length > 0 &&
      plan.tasks.every((task) => task.status === "completed"),
  );
}

export function looksLikeNonPlanPrompt(instruction: string): boolean {
  const text = instruction.trim();
  if (!text) return false;
  if (EXPLICIT_PLAN_COMMAND_RE.test(text)) return false;
  if (GREETING_RE.test(text)) return true;
  return NON_PLAN_QUESTION_RE.test(text);
}

export function findMissingCarryoverCourseIds(
  activePlan: Schema["PlanVersion"] | null,
  selectedCourseIds: readonly string[],
  plannableCourses: readonly Schema["Course"][],
): string[] {
  if (!activePlan) return [];
  const plannableSet = new Set(plannableCourses.map((c) => c.id));
  const selectedSet = new Set(selectedCourseIds);
  const missing = new Set<string>();
  for (const task of activePlan.tasks) {
    if (
      task.required &&
      task.status !== "completed" &&
      plannableSet.has(task.courseId) &&
      !selectedSet.has(task.courseId)
    ) {
      missing.add(task.courseId);
    }
  }
  return [...missing];
}

export function computeProactiveSwitchRisk(params: {
  chatMode: "auto" | "plan" | "qa";
  scopeMode: "continue" | "fresh";
  activePlan: Schema["PlanVersion"] | null;
  viewingHistory: Schema["PlanVersion"] | null;
  selectedCourseIds: readonly string[];
  plannableCourses: readonly Schema["Course"][];
  courseNameMap: Readonly<Record<string, string>>;
}): ProactiveSwitchRisk | null {
  const {
    chatMode,
    scopeMode,
    activePlan,
    viewingHistory,
    selectedCourseIds,
    plannableCourses,
    courseNameMap,
  } = params;
  if (chatMode === "qa" || !activePlan || scopeMode !== "continue") {
    return null;
  }

  if (viewingHistory && viewingHistory.id !== activePlan.id) {
    return {
      message: `正在预览「${planDisplayName(viewingHistory)}」，当前「延续重排」会改动执行中的「${planDisplayName(activePlan)}」`,
      actionLabel: "切为「新方案」",
      actionKind: "switch_fresh_only",
    };
  }

  const allCompleted = isPlanAllCompleted(activePlan);
  const hasAddedNewCourse = selectedCourseIds.some(
    (id) => !activePlan.courseIds.includes(id),
  );
  if (allCompleted && !hasAddedNewCourse) {
    return {
      message:
        "当前方案任务已全部完成，「延续重排」无剩余待排任务，开启新一轮规划建议用「新方案」",
      actionLabel: "切为「新方案」",
      actionKind: "switch_fresh_only",
    };
  }

  const missingIds = findMissingCarryoverCourseIds(
    activePlan,
    selectedCourseIds,
    plannableCourses,
  );
  if (missingIds.length > 0) {
    const names = missingIds
      .map((id) => courseNameMap[id] ?? id.slice(0, 6))
      .join("、");
    return {
      message: `「延续重排」须包含原方案未完成课程（缺少：${names}），仅排所选课程请切为「新方案」`,
      actionLabel: "切为「新方案」",
      actionKind: "switch_fresh_only",
    };
  }

  return null;
}

export function evaluatePlanExecutionGuard(params: {
  instruction: string;
  chatMode: "auto" | "plan" | "qa";
  scopeMode: "continue" | "fresh";
  forcePlan?: boolean;
  activePlan: Schema["PlanVersion"] | null;
  viewingHistory: Schema["PlanVersion"] | null;
  selectedCourseIds: readonly string[];
  plannableCourses: readonly Schema["Course"][];
  courseNameMap: Readonly<Record<string, string>>;
}): SwitchGuardResult | null {
  const {
    instruction,
    chatMode,
    scopeMode,
    forcePlan,
    activePlan,
    viewingHistory,
    selectedCourseIds,
    plannableCourses,
    courseNameMap,
  } = params;

  const allCompleted = isPlanAllCompleted(activePlan);
  const hasAddedNewCourse = activePlan
    ? selectedCourseIds.some((id) => !activePlan.courseIds.includes(id))
    : false;
  const continueBlockedByCompletion = Boolean(
    activePlan &&
      scopeMode === "continue" &&
      allCompleted &&
      !hasAddedNewCourse,
  );

  // 1. User manually locked「排程」but typed a question/advice/greeting
  if (
    chatMode === "plan" &&
    !forcePlan &&
    looksLikeNonPlanPrompt(instruction)
  ) {
    if (continueBlockedByCompletion && activePlan) {
      return {
        code: "plan_mode_on_question",
        title: "检测到手动开关组合不匹配",
        message: `你当前手动将底部开关设为了「**排程 + 延续重排**」，但这句话更像是在咨询复习建议；同时当前方案「**${planDisplayName(activePlan)}**」的任务已全部完成，使用「延续重排」也没有剩余待排任务。\n\n请选择你真正想做的操作：`,
        actions: [
          {
            label: "切回「智能」回答建议",
            kind: "switch_auto",
            primary: true,
          },
          {
            label: "改用「新方案」开启新一轮排程",
            kind: "switch_fresh_plan",
          },
        ],
      };
    }
    return {
      code: "plan_mode_on_question",
      title: "底部开关当前锁定在「排程」模式",
      message:
        "你当前手动将底部开关锁定在了「**排程**」模式，但这句话更像是在咨询建议或提问。强行按排程提交容易生成无关草案或触发任务契约报错。\n\n建议切回「智能」模式直接为你解答：",
      actions: [
        {
          label: "切回「智能」回答这个问题",
          kind: "switch_auto",
          primary: true,
        },
        {
          label: "仍按此要求排程",
          kind: "force_continue_send",
        },
      ],
    };
  }

  // 2. Previewing a historical plan while「延续重排」is active
  if (
    activePlan &&
    viewingHistory &&
    viewingHistory.id !== activePlan.id &&
    scopeMode === "continue"
  ) {
    const previewName = planDisplayName(viewingHistory);
    const activeName = planDisplayName(activePlan);
    return {
      code: "continue_while_previewing",
      title: "当前处于「参考预览」状态",
      message: `你正在预览历史方案「**${previewName}**」，而底部开关选的是「**延续重排**」（会基于当前执行方案「**${activeName}**」调整）。\n\n请先确认要操作的方案：`,
      actions: [
        {
          label: `先切为执行「${previewName}」`,
          kind: "activate_preview",
          primary: true,
          previewVersionId: viewingHistory.id,
        },
        {
          label: "改用「新方案」新建独立计划",
          kind: "switch_fresh_plan",
        },
        {
          label: `仍延续重排「${activeName}」`,
          kind: "force_continue_send",
        },
      ],
    };
  }

  // 3. Active plan is 100% completed while「延续重排」is selected
  if (continueBlockedByCompletion && activePlan) {
    return {
      code: "continue_on_all_completed",
      title: "当前方案已全部完成，无法「延续重排」",
      message: `当前方案「**${planDisplayName(activePlan)}**」中的 ${activePlan.tasks.length} 项任务已全部完成，底部手动开关选的是「**延续重排**」（仅重排未完成任务），因此不会产生新的复习安排。\n\n如需开启二轮复习或重新制定课表，请切为「**新方案**」：`,
      actions: [
        {
          label: "改用「新方案」开启新一轮排程",
          kind: "switch_fresh_plan",
          primary: true,
        },
        {
          label: "切回「智能」先聊聊复习建议",
          kind: "switch_auto",
        },
      ],
    };
  }

  // 4.「延续重排」selected, but selectedCourseIds omits courses with pending required tasks
  if (activePlan && scopeMode === "continue") {
    const missingIds = findMissingCarryoverCourseIds(
      activePlan,
      selectedCourseIds,
      plannableCourses,
    );
    if (missingIds.length > 0) {
      const missingNames = missingIds
        .map((id) => courseNameMap[id] ?? id.slice(0, 6))
        .join("、");
      return {
        code: "continue_missing_courses",
        title: "「延续重排」选课范围不完整",
        message: `你当前底部开关选了「**延续重排**」，但原方案中「**${missingNames}**」仍有未完成的必做任务未包含在本次选课中。\n\n若只想为当前所选课程单独做计划，请切为「**新方案**」；或补选缺失课程后再延续重排：`,
        actions: [
          {
            label: "改用「新方案」仅排所选课程",
            kind: "switch_fresh_plan",
            primary: true,
          },
          {
            label: `自动补选「${missingNames}」并重排`,
            kind: "add_missing_courses",
            missingCourseIds: missingIds,
          },
        ],
      };
    }
  }

  return null;
}

export function evaluateQaModeOnPlanGuard(): SwitchGuardResult {
  return {
    code: "qa_mode_on_plan_request",
    title: "底部开关当前锁定在「问答」模式",
    message:
      "你当前手动将底部开关锁定在了「**问答**」模式，但这句话看起来是在要求制定或调整复习排程（强行按课件问答检索通常会答非所问）。\n\n是否要切换模式直接为你生成计划？",
    actions: [
      {
        label: "切回「智能」并生成计划",
        kind: "switch_plan_mode",
        primary: true,
      },
      {
        label: "仍按资料问答检索课件",
        kind: "force_continue_send",
      },
    ],
  };
}

export function buildSwitchAwareErrorGuidance(
  rawMessage: string,
  params: {
    chatMode: "auto" | "plan" | "qa";
    scopeMode: "continue" | "fresh";
    hasActivePlan: boolean;
    allCompleted: boolean;
  },
): {
  message: string;
  canRetryFresh: boolean;
  canSwitchAuto: boolean;
} {
  const hints: string[] = [];
  let canRetryFresh = false;
  let canSwitchAuto = false;

  if (params.chatMode === "plan") {
    hints.push(
      "检测到你手动锁定了「排程」模式，如果只是提问建议或查询进度，请切回「智能」模式。",
    );
    canSwitchAuto = true;
  } else if (params.chatMode === "qa") {
    hints.push(
      "检测到你手动锁定了「问答」模式，如果要调整或生成排程，请切回「智能」或「排程」模式。",
    );
    canSwitchAuto = true;
  }

  if (params.hasActivePlan && params.scopeMode === "continue") {
    if (params.allCompleted) {
      hints.push(
        "当前方案任务已全部完成，使用「延续重排」会缺少待排任务，建议改用「新方案」。",
      );
    } else {
      hints.push(
        "当前处于「延续重排」模式，对旧任务约束更严；可点击下方按钮改用「新方案」生成。",
      );
    }
    canRetryFresh = true;
  }

  const suffix = hints.length ? `\n\n开关排查提示：${hints.join(" ")}` : "";
  return {
    message: `${rawMessage}${suffix}`,
    canRetryFresh,
    canSwitchAuto,
  };
}
