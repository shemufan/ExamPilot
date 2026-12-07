import { afterEach, describe, expect, it } from "vitest";
import { daysToExam } from "../../src/workspace/courses";
import {
  activeMode,
  setNearestExam,
  usePreferences,
} from "../../src/workspace/preferences";

afterEach(() => {
  setNearestExam(null);
  usePreferences().update({ mode: "focus", autoSprint: true, sprintDays: 3 });
});

describe("exam countdown", () => {
  it("uses Shanghai calendar days, including across UTC midnight boundaries", () => {
    expect(
      daysToExam("2026-12-09T09:00:00+08:00", new Date("2026-12-05T20:00:00Z")),
    ).toBe(3);
    expect(
      daysToExam("2026-12-05T09:00:00+08:00", new Date("2026-12-05T20:00:00Z")),
    ).toBe(-1);
  });

  it("triggers auto-sprint only for upcoming exams within threshold, not past exams", () => {
    const { update } = usePreferences();
    update({ mode: "focus", autoSprint: true, sprintDays: 3 });

    setNearestExam(-1);
    expect(activeMode.value).toBe("focus");

    setNearestExam(5);
    expect(activeMode.value).toBe("focus");

    setNearestExam(2);
    expect(activeMode.value).toBe("sprint");

    setNearestExam(0);
    expect(activeMode.value).toBe("sprint");
  });
});
