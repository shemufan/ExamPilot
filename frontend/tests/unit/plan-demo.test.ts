import { expect, it } from "vitest";
import {
  adjustTaskStart,
  confirmDemoDraft,
  currentTasks,
  demoDraft,
  draft,
  taskStats,
  validateDraft,
} from "../../src/features/plan/demo";

it("keeps the active plan on conflict and excludes the optional diagnostic", () => {
  currentTasks.value = [];
  draft.value = demoDraft(new Date("2026-12-06T00:00:00Z"));
  expect(confirmDemoDraft(60)).toBe(false);
  expect(currentTasks.value).toEqual([]);
  expect(draft.value).not.toBeNull();
  expect(confirmDemoDraft(180)).toBe(true);
  expect(taskStats(currentTasks.value)).toEqual({
    required: 2,
    completed: 0,
    percent: 0,
  });
  expect(draft.value).toBeNull();
});

it("flags cross-day start adjustments and preserves task duration when adjusted back", () => {
  currentTasks.value = [];
  const tasks = demoDraft(new Date("2026-12-06T00:00:00Z"));
  const first = tasks[0];

  adjustTaskStart(first, "23:30");
  expect(validateDraft(tasks, 180)).toEqual(
    expect.arrayContaining([expect.stringContaining("跨日")]),
  );

  adjustTaskStart(first, "09:00");
  expect(first.end).toBe("2026-12-06T10:00:00+08:00");
  expect(validateDraft(tasks, 180)).toEqual([]);
});
