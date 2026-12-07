import { expect, it } from "vitest";
import {
  chooseDemo,
  demoAttempts,
  questionsByCourse,
  scoreDemo,
} from "../../src/features/assessment/demo";
it("distinguishes deferral and skipping while preserving a measurement", () => {
  demoAttempts.os = { decision: "completed", measuredScore: 70 };
  chooseDemo("os", "deferred");
  expect(demoAttempts.os).toEqual({ decision: "deferred", measuredScore: 70 });
  chooseDemo("os", "skipped");
  expect(demoAttempts.os).toEqual({ decision: "skipped", measuredScore: 70 });
});
it("rejects incomplete answers and records a numeric zero for a valid attempt", () => {
  const questions = questionsByCourse.os;
  expect(scoreDemo(questions, { "os-1": 0 })).toBeNull();
  expect(scoreDemo(questions, { "os-1": 0, "os-2": 0, "os-3": 2 })).toEqual({
    correct: 0,
    score: 0,
  });
});
