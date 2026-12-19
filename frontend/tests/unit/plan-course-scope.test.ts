import { describe, expect, it } from "vitest";
import type { components } from "../../src/types/api.generated";
import {
  PLAN_JOB_STAGE_ORDER,
  planningHistory,
  buildAssistantPlanSummary,
  defaultPlanNameForCourses,
  describePlanningStage,
  formatCourseQuestionReply,
  isCourseExamExpired,
  isCoursePlannable,
  partitionPlanCourses,
  planDisplayName,
  taskVisualTone,
} from "../../src/features/plan/courseScope";

type Schema = components["schemas"];

describe("plan courseScope & semantic helpers", () => {
  const now = Date.parse("2026-12-18T10:00:00+08:00");

  it("partitions future-exam, expired-exam, and unscheduled courses accurately", () => {
    const courses = [
      { id: "c_future", name: "软件工程", examAt: "2026-12-25T09:00:00+08:00" },
      { id: "c_now", name: "编译原理", examAt: "2026-12-18T10:00:00+08:00" },
      { id: "c_past", name: "离散数学", examAt: "2026-12-10T09:00:00+08:00" },
      { id: "c_none", name: "计算机网络", examAt: null },
    ];

    expect(isCoursePlannable(courses[0], now)).toBe(true);
    expect(isCourseExamExpired(courses[0], now)).toBe(false);
    expect(isCourseExamExpired(courses[1], now)).toBe(true);
    expect(isCoursePlannable(courses[1], now)).toBe(false);
    expect(isCourseExamExpired(courses[2], now)).toBe(true);
    expect(isCoursePlannable(courses[3], now)).toBe(false);
    expect(isCourseExamExpired(courses[3], now)).toBe(false);

    const partitioned = partitionPlanCourses(courses, now);
    expect(partitioned.plannable.map((c) => c.id)).toEqual(["c_future"]);
    expect(partitioned.expired.map((c) => c.id)).toEqual(["c_now", "c_past"]);
    expect(partitioned.unscheduled.map((c) => c.id)).toEqual(["c_none"]);
  });

  it("maps study tasks to Reclaim semantic visual tones", () => {
    expect(taskVisualTone({ done: true, kind: "review", priority: 1 })).toBe(
      "completed",
    );
    expect(
      taskVisualTone({
        done: false,
        kind: "review",
        priority: 1,
        executionState: "needs_adjustment",
      }),
    ).toBe("conflict");
    expect(
      taskVisualTone({
        done: false,
        kind: "practice",
        priority: 2,
        executionState: "unavailable",
      }),
    ).toBe("conflict");
    expect(
      taskVisualTone({
        done: false,
        kind: "practice",
        priority: 2,
        executionState: "valid",
      }),
    ).toBe("practice");
    expect(
      taskVisualTone({
        done: false,
        kind: "optional_diagnostic",
        priority: 4,
      }),
    ).toBe("diagnostic");
    expect(taskVisualTone({ done: false, kind: "review", priority: 2 })).toBe(
      "focus",
    );
    expect(taskVisualTone({ done: false, kind: "review", priority: 3 })).toBe(
      "review",
    );
  });

  it("formats custom plan display names and defaults cleanly", () => {
    expect(planDisplayName({ name: "两科冲刺方案", versionNumber: 3 })).toBe(
      "两科冲刺方案",
    );
    expect(planDisplayName({ name: "   ", versionNumber: 2 })).toBe(
      "V2 复习计划",
    );
    expect(planDisplayName(null, "默认标题")).toBe("默认标题");

    expect(defaultPlanNameForCourses([])).toBe("自定义复习计划");
    expect(defaultPlanNameForCourses([{ name: "操作系统" }])).toBe(
      "操作系统专项复习计划",
    );
    expect(
      defaultPlanNameForCourses([{ name: "操作系统" }, { name: "软件工程" }]),
    ).toBe("操作系统 + 软件工程 备考计划");
    expect(
      defaultPlanNameForCourses([
        { name: "操作系统" },
        { name: "软件工程" },
        { name: "计算机网络" },
      ]),
    ).toBe("操作系统等 3 门课备考计划");
  });

  it("describes all planning stages and builds structured assistant summaries", () => {
    for (const stage of PLAN_JOB_STAGE_ORDER) {
      const info = describePlanningStage(
        stage,
        ["软件工程", "操作系统"],
        "周末多练题",
      );
      expect(info.title.length).toBeGreaterThan(2);
      expect(info.detail.length).toBeGreaterThan(4);
    }

    const baseDraft: Schema["PlanDraft"] = {
      draftId: "d1",
      mode: "initial",
      revision: 1,
      inputRevision: 1,
      basePlanVersionId: null,
      status: "draft",
      feasibility: "feasible",
      canConfirm: true,
      stale: false,
      courseIds: ["c1"],
      name: "软工专项",
      strategySummary: "优先复习核心架构考点，周末安排巩固练习。",
      createdAt: "2026-12-18T10:00:00Z",
      tasks: [
        {
          taskKey: "t1",
          courseId: "c1",
          knowledgePointIds: ["kp1"],
          title: "软件工程框架",
          kind: "review",
          required: true,
          status: "not_started",
          estimatedMinutes: 60,
          remainingMinutes: 60,
          priority: 1,
          startAt: "2026-12-19T09:00:00+08:00",
          endAt: "2026-12-19T10:00:00+08:00",
          dependencyTaskKeys: [],
          sourceRefs: [],
          fixedStartAt: null,
          reason: "考前高权重核心概念",
          executionState: "valid",
          executionReasons: [],
          overdue: false,
          progressRevision: 0,
        },
      ],
      unscheduledTasks: [],
      conflicts: [],
      gapMinutes: null,
      diff: [],
    };

    const feasibleText = buildAssistantPlanSummary(baseDraft, {
      c1: "软件工程",
    });
    expect(feasibleText).toContain("优先复习核心架构考点");
    expect(feasibleText).toContain("**软件工程**");
    expect(feasibleText).toContain("硬约束校验");

    const insufficientText = buildAssistantPlanSummary(
      {
        ...baseDraft,
        strategySummary: null,
        feasibility: "proven_insufficient",
        canConfirm: false,
        gapMinutes: 90,
        unscheduledTasks: [
          {
            taskKey: "t2",
            courseId: "c1",
            knowledgePointIds: ["kp2"],
            title: "测试策略",
            required: true,
            estimatedMinutes: 45,
            reasonCode: "NO_TIME_BEFORE_EXAM",
            reason: "考前时段不足",
          },
        ],
      },
      { c1: "软件工程" },
    );
    expect(insufficientText).toContain("软工专项");
    expect(insufficientText).toContain("90 分钟");
  });

  it("describes routing/qa stages and formats grounded course QA answers", () => {
    expect(describePlanningStage("route_intent", ["软件工程"]).title).toContain(
      "意图",
    );
    expect(describePlanningStage("course_qa", ["软件工程"]).title).toContain(
      "资料问答",
    );

    const answer: Schema["CourseQuestion"] = {
      id: "q_1",
      courseId: "c1",
      question: "软件不会磨损是什么意思？",
      createdAt: "2026-12-18T10:00:00Z",
      answerParts: [
        {
          type: "course_evidence",
          text: "软件不像硬件那样因物理老化失效，但会因变更退化。",
          sources: [
            {
              chunkId: "ch1",
              materialId: "m1",
              fileName: "Chapter_01-new.pdf",
              page: 6,
              valid: true,
            },
            {
              chunkId: "ch2",
              materialId: "m1",
              fileName: "Chapter_01-new.pdf",
              page: 6,
              valid: true,
            },
          ],
        },
      ],
      limitations: ["当前仅检索到第一章资料。"],
    };
    const formatted = formatCourseQuestionReply(answer);
    expect(formatted.text).toContain("课件依据");
    expect(formatted.text).toContain("软件不像硬件");
    expect(formatted.text).toContain("补充说明");
    expect(formatted.sources).toEqual([
      { materialId: "m1", fileName: "Chapter_01-new.pdf", page: 6 },
    ]);
  });
});

it("renders each planning step once after polling, retry and completion", () => {
  const initial = planningHistory([], "load_snapshot", ["Java"]);
  const duplicate = [...initial, ...initial];
  const generating = planningHistory(duplicate, "generate_tasks", ["Java"]);
  expect(generating.map((s) => s.stage)).toEqual([
    "load_snapshot",
    "generate_tasks",
  ]);
  expect(generating.map((s) => s.done)).toEqual([true, false]);
  expect(planningHistory(generating, "generate_tasks", ["Java"])).toEqual(
    generating,
  );
  expect(planningHistory(generating, "load_snapshot", ["Java"])).toEqual(
    initial,
  );
  const done = planningHistory(
    generating,
    "save_draft",
    ["Java"],
    undefined,
    true,
  );
  expect(done.map((s) => s.stage)).toEqual(PLAN_JOB_STAGE_ORDER);
  expect(done.every((s) => s.done)).toBe(true);
});
