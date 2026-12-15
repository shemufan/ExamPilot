import { describe, expect, it } from "vitest";
import {
  fragmentChoice,
  nearestExam,
  taskReading,
} from "../../src/workspace/studyLinks";
describe("学习入口", () => {
  const source = {
    valid: true,
    page: 3,
    materialId: "m2",
    chunkId: "c2",
    fileName: "讲义.pdf",
  };
  const task = {
    courseId: "b",
    taskKey: "t",
    kind: "review" as const,
    executionState: "valid" as const,
    sourceRefs: [{ ...source, valid: false, page: 1 }, source],
  };
  it("从当前计划进入有效来源，保留课程和任务身份", () => {
    expect(taskReading(task, "v2")).toEqual({
      path: "/learning",
      query: {
        course: "b",
        task: "t",
        plan: "v2",
        material: "m2",
        page: 3,
        chunk: "c2",
      },
    });
  });
  it("历史版本与草案的资料入口没有进度写入上下文", () => {
    expect(taskReading(task)?.query).not.toHaveProperty("task");
  });
  it("无来源、冲突和可选诊断不能作为直接复习入口", () => {
    expect(taskReading({ ...task, sourceRefs: [] })).toBeUndefined();
    expect(
      taskReading({ ...task, executionState: "needs_adjustment" }),
    ).toBeUndefined();
    expect(
      taskReading({ ...task, kind: "optional_diagnostic" }),
    ).toBeUndefined();
  });
  it("按实际考试时间选择，不受列表顺序和已结束考试影响", () => {
    const now = Date.parse("2026-12-15T10:30:00+08:00");
    const xs = [
      { examAt: null },
      { examAt: "2026-12-15T10:00:00+08:00" },
      { examAt: "2026-12-16T11:00:00+08:00" },
      { examAt: "2026-12-15T14:00:00+08:00" },
    ];
    expect(nearestExam(xs, now)).toBe(xs[3]);
    expect(nearestExam(xs.slice(0, 2), now)).toBeUndefined();
  });
  it("碎片模式优先续答，再按笔记、知识卡片、短测验、准备资料排列", () => {
    expect(fragmentChoice(true, true, true, true)).toBe("quiz");
    expect(fragmentChoice(false, true, true, true)).toBe("notes");
    expect(fragmentChoice(false, false, true, true)).toBe("cards");
    expect(fragmentChoice(false, false, false, true)).toBe("test");
    expect(fragmentChoice(false, false, false, false)).toBe("prepare");
  });
});
