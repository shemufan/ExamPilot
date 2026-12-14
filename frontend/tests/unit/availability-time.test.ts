import { describe, it, expect } from "vitest";
import {
  timeOptions,
  duration,
} from "../../src/features/availability/timeOptions";
describe("availability time choices", () => {
  it.each([15, 30] as const)(
    "limits midnight to the end picker for %i-minute steps",
    (step) => {
      const starts = timeOptions(step, false, "24:00");
      expect(starts).toHaveLength(1440 / step);
      expect(starts[0]).toBe("00:00");
      expect(starts).not.toContain("24:00");
      expect(timeOptions(step, true, "24:00")).toEqual([...starts, "24:00"]);
    },
  );
  it("preserves saved minutes and quarter hours when changing steps", () => {
    expect(timeOptions(30, false, "19:15")).toContain("19:15");
    expect(timeOptions(15, true, "23:56").slice(-3)).toEqual([
      "23:45",
      "23:56",
      "24:00",
    ]);
    expect(
      timeOptions(30, true, "19:00").filter((t) => t === "19:00"),
    ).toHaveLength(1);
  });
  it("shows exact durations without rounding short slots", () => {
    expect([0, 15, 60, 75, 1440].map(duration)).toEqual([
      "—",
      "15 分钟",
      "1 小时",
      "1 小时 15 分钟",
      "24 小时",
    ]);
  });
});
