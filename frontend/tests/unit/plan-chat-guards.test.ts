import { describe, expect, it } from "vitest";
import {
  buildSwitchAwareErrorGuidance,
  computeProactiveSwitchRisk,
  evaluatePlanExecutionGuard,
  evaluateQaModeOnPlanGuard,
  isPlanAllCompleted,
  looksLikeNonPlanPrompt,
} from "../../src/features/plan/chatGuards";
import type { components } from "../../src/types/api.generated";

type Schema = components["schemas"];

function makeCourse(id: string, name: string): Schema["Course"] {
  return {
    id,
    name,
    description: "",
    priority: 2,
    examAt: "2027-01-10T09:00:00Z",
    revision: 1,
    createdAt: "2026-12-01T00:00:00Z",
    updatedAt: "2026-12-01T00:00:00Z",
    diagnosticDecision: "skipped",
    diagnosticCompleted: false,
  };
}

function makeTask(
  taskKey: string,
  courseId: string,
  status: Schema["TaskStatus"],
): Schema["StudyTask"] {
  return {
    taskKey,
    courseId,
    knowledgePointIds: ["kp-1"],
    title: "任务",
    kind: "review",
    reason: "复习",
    required: true,
    estimatedMinutes: 45,
    priority: 2,
    dependencyTaskKeys: [],
    sourceRefs: [],
    startAt: "2026-12-20T09:00:00Z",
    endAt: "2026-12-20T09:45:00Z",
    status,
    remainingMinutes: status === "completed" ? 0 : 45,
    progressRevision: 1,
    overdue: false,
    executionState: "valid",
    executionReasons: [],
    fixedStartAt: null,
  };
}

function makePlan(
  id: string,
  name: string,
  courseIds: string[],
  tasks: Schema["StudyTask"][],
): Schema["PlanVersion"] {
  return {
    id,
    name,
    status: "active",
    versionNumber: 1,
    courseIds,
    basePlanVersionId: null,
    confirmedAt: "2026-12-10T09:00:00Z",
    tasks,
  };
}

describe("plan chat switch-combination guards", () => {
  const c1 = makeCourse("c1", "软件工程");
  const c2 = makeCourse("c2", "计算机网络");
  const courseNameMap = { c1: "软件工程", c2: "计算机网络" };

  it("distinguishes advice/questions from explicit scheduling commands", () => {
    expect(
      looksLikeNonPlanPrompt(
        "现在我已经完成了一轮复习，你可以给我些二轮复习的建议吗",
      ),
    ).toBe(true);
    expect(looksLikeNonPlanPrompt("第一章有哪些考点？")).toBe(true);
    expect(looksLikeNonPlanPrompt("你好")).toBe(true);
    expect(
      looksLikeNonPlanPrompt("帮我重新安排软件工程二轮复习计划，周末多练题"),
    ).toBe(false);
    expect(looksLikeNonPlanPrompt("把这周复习任务每天安排 2 小时")).toBe(false);
  });

  it("blocks plan + continue on a 100%-completed plan when asking for advice and names both switches", () => {
    const completedPlan = makePlan(
      "v1",
      "软件工程专项",
      ["c1"],
      [makeTask("t1", "c1", "completed")],
    );
    expect(isPlanAllCompleted(completedPlan)).toBe(true);

    const guard = evaluatePlanExecutionGuard({
      instruction: "现在我已经完成了一轮复习，你可以给我些二轮复习的建议吗",
      chatMode: "plan",
      scopeMode: "continue",
      activePlan: completedPlan,
      viewingHistory: null,
      selectedCourseIds: ["c1"],
      plannableCourses: [c1],
      courseNameMap,
    });
    expect(guard?.code).toBe("plan_mode_on_question");
    expect(guard?.message).toContain("排程 + 延续重排");
    expect(guard?.actions.map((a) => a.kind)).toEqual([
      "switch_auto",
      "switch_fresh_plan",
    ]);
  });

  it("blocks continue replan on a 100%-completed plan even for explicit schedule commands", () => {
    const completedPlan = makePlan(
      "v1",
      "软件工程专项",
      ["c1"],
      [makeTask("t1", "c1", "completed")],
    );
    const guard = evaluatePlanExecutionGuard({
      instruction: "帮我生成二轮复习计划",
      chatMode: "auto",
      scopeMode: "continue",
      activePlan: completedPlan,
      viewingHistory: null,
      selectedCourseIds: ["c1"],
      plannableCourses: [c1],
      courseNameMap,
    });
    expect(guard?.code).toBe("continue_on_all_completed");
    expect(guard?.actions[0].kind).toBe("switch_fresh_plan");

    const risk = computeProactiveSwitchRisk({
      chatMode: "auto",
      scopeMode: "continue",
      activePlan: completedPlan,
      viewingHistory: null,
      selectedCourseIds: ["c1"],
      plannableCourses: [c1],
      courseNameMap,
    });
    expect(risk?.actionKind).toBe("switch_fresh_only");
  });

  it("allows continue replan on a completed plan when a brand-new course is added", () => {
    const completedPlan = makePlan(
      "v1",
      "软件工程专项",
      ["c1"],
      [makeTask("t1", "c1", "completed")],
    );
    const guard = evaluatePlanExecutionGuard({
      instruction: "帮我把计算机网络也加进复习计划",
      chatMode: "auto",
      scopeMode: "continue",
      activePlan: completedPlan,
      viewingHistory: null,
      selectedCourseIds: ["c1", "c2"],
      plannableCourses: [c1, c2],
      courseNameMap,
    });
    expect(guard).toBeNull();
  });

  it("detects missing carryover courses in continue mode", () => {
    const plan = makePlan(
      "v1",
      "双科计划",
      ["c1", "c2"],
      [
        makeTask("t1", "c1", "not_started"),
        makeTask("t2", "c2", "not_started"),
      ],
    );
    const guard = evaluatePlanExecutionGuard({
      instruction: "帮我重新排程计算机网络",
      chatMode: "plan",
      scopeMode: "continue",
      activePlan: plan,
      viewingHistory: null,
      selectedCourseIds: ["c2"],
      plannableCourses: [c1, c2],
      courseNameMap,
    });
    expect(guard?.code).toBe("continue_missing_courses");
    expect(guard?.message).toContain("软件工程");
    expect(guard?.actions[1].missingCourseIds).toEqual(["c1"]);
  });

  it("warns when continue replan is triggered while previewing another historical version", () => {
    const active = makePlan(
      "v2",
      "新方案",
      ["c1"],
      [makeTask("t2", "c1", "not_started")],
    );
    const preview = makePlan(
      "v1",
      "旧方案",
      ["c1"],
      [makeTask("t1", "c1", "completed")],
    );
    const guard = evaluatePlanExecutionGuard({
      instruction: "帮我重新安排复习计划",
      chatMode: "auto",
      scopeMode: "continue",
      activePlan: active,
      viewingHistory: preview,
      selectedCourseIds: ["c1"],
      plannableCourses: [c1],
      courseNameMap,
    });
    expect(guard?.code).toBe("continue_while_previewing");
    expect(guard?.actions[0].previewVersionId).toBe("v1");
  });

  it("returns actionable qa-mode guard and switch-aware error guidance", () => {
    const qaGuard = evaluateQaModeOnPlanGuard();
    expect(qaGuard.code).toBe("qa_mode_on_plan_request");
    expect(qaGuard.actions[0].kind).toBe("switch_plan_mode");

    const guided = buildSwitchAwareErrorGuidance("模型输出不符合任务契约。", {
      chatMode: "plan",
      scopeMode: "continue",
      hasActivePlan: true,
      allCompleted: true,
    });
    expect(guided.canRetryFresh).toBe(true);
    expect(guided.canSwitchAuto).toBe(true);
    expect(guided.message).toContain("开关排查提示");
    expect(guided.message).toContain("排程");
    expect(guided.message).toContain("新方案");
  });
});
