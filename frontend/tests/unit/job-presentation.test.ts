import { describe, expect, it } from "vitest";
import { ApiError } from "../../src/api/errors";
import {
  describeJob,
  formatConflictCode,
  formatTaskReasons,
  formatPlanImpactReasons,
  formatUnscheduledReason,
  formatUserError,
} from "../../src/workspace/jobPresentation";

describe("jobPresentation Chinese formatting", () => {
  it("translates plan impact reason codes into Chinese without raw enums", () => {
    expect(
      formatPlanImpactReasons([
        "TASK_PROGRESS_CHANGED",
        "PLANNING_INPUT_CHANGED",
        "MASTERY_CHANGED",
        "UNKNOWN_CUSTOM_CODE",
      ]),
    ).toEqual([
      "任务完成进度已更新",
      "规划条件已变更",
      "知识点掌握度已更新",
      "相关学习状态已更新",
    ]);
  });

  it("translates conflict and unscheduled reason codes to Chinese", () => {
    expect(
      formatTaskReasons(["OVERDUE", "OUTSIDE_AVAILABILITY", "OVERDUE"]),
    ).toBe("已过原定结束时间、超出可用学习时段");
    expect(formatConflictCode("OUTSIDE_AVAILABILITY")).toBe("超出可用学习时段");
    expect(formatUnscheduledReason("NO_TIME_BEFORE_EXAM")).toBe(
      "考前可用时间不足",
    );
  });

  it("formats ApiError without exposing English error codes", () => {
    const err = new ApiError(403, {
      code: "MODEL_CONSENT_REQUIRED",
      message: "请先授权此课程的答疑。",
      details: {},
      requestId: "req-123",
      retryable: false,
    });
    expect(formatUserError(err, "默认错误")).toBe("请先授权此课程的答疑。");
  });

  it("describes running and pending jobs in Chinese without jobId", () => {
    const running = describeJob({
      jobId: "b3ear373-1111-2222-3333-444455556666",
      kind: "material_processing",
      status: "running",
      stage: "parse_pages",
      attempt: 1,
      resourceId: null,
      courseIds: ["c1"],
      createdAt: "2026-12-11T00:00:00Z",
      updatedAt: "2026-12-11T00:00:00Z",
      cancelRequested: false,
      canRetry: false,
      result: null,
      error: null,
    });
    expect(running).toBe("处理中 · 提取正文文字／识别扫描页");
    expect(running).not.toContain("b3ear373");
  });
});
