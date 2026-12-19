import { describe, expect, it } from "vitest";
import {
  memory,
  intervalDays,
  planningInstruction,
  saveOptions,
  rememberPaper,
  isLearningQuiz,
  completedQuiz,
} from "../../src/features/assessment/memory";

describe("study rhythm", () => {
  it("discounts older results and limits a one-question success", () => {
    const start = "2026-12-19T06:00:00Z";
    const first = memory(100, 1, start, Date.parse(start));
    const later = memory(100, 1, start, Date.parse(start) + 3 * 86400000);
    expect(first.estimated).toBeGreaterThan(later.estimated);
    expect(later.due).toBe(Date.parse(start) + 3 * 86400000);
    expect(intervalDays(100, 5)).toBe(7);
    expect(intervalDays(40, 5)).toBe(1);
  });
  it("keeps opt-outs separate from the user prompt", () => {
    saveOptions({ quiz: true, breaks: false, spaced: false });
    expect(planningInstruction("备考")).toBe(
      "备考\n关闭自动休息\n关闭智能间隔复习",
    );
    saveOptions({ quiz: true, breaks: true, spaced: true });
    expect(planningInstruction("备考")).toBe("备考");
  });
  it("only reuses submitted practice results", () => {
    rememberPaper("paper", [], undefined, "task");
    expect(isLearningQuiz("paper")).toBe(true);
    expect(completedQuiz("task")).toBe(false);
    rememberPaper("paper", ["point"], "2026-12-19T06:00:00Z");
    expect(completedQuiz("task")).toBe(true);
  });
});
