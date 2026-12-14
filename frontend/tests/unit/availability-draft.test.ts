import { afterEach, describe, it, expect, vi } from "vitest";
import {
  mergeWeeklySlots,
  readDraft,
  storeDraft,
} from "../../src/features/availability/draft";
afterEach(() => vi.unstubAllGlobals());
describe("可用时间防丢失", () => {
  it("保留原先的工作日时段，重复追加周末不会重复计时", () => {
    const weekday = { weekday: 1, start: "19:00", end: "21:30" };
    const weekend = { weekday: 6, start: "09:00", end: "12:00" };
    const result = mergeWeeklySlots([weekday], [weekend]);
    expect(result).toEqual([weekday, weekend]);
    expect(mergeWeeklySlots(result, [weekend])).toEqual(result);
  });
  it("合并同日跨多个区间的重叠，保留相邻时段和原始快照", () => {
    const s = (start: string, end: string) => ({ weekday: 3, start, end });
    const before = [
      s("10:00", "11:00"),
      s("13:00", "15:00"),
      s("15:00", "24:00"),
    ];
    expect(mergeWeeklySlots(before, [s("10:30", "14:00")])).toEqual([
      s("10:00", "15:00"),
      s("15:00", "24:00"),
    ]);
    expect(before[0].end).toBe("11:00");
  });
  it("按账号恢复未填完的时间、日期和上限，保存后清除", () => {
    const cache = new Map();
    vi.stubGlobal("sessionStorage", {
      getItem: (k: string) => cache.get(k),
      removeItem: (k: string) => cache.delete(k),
      setItem: (k: string, v: string) => cache.set(k, v),
    });
    const draft = {
      revision: 2,
      planningStartLocal: "",
      timezone: "Asia/Shanghai",
      dailyLimitMinutes: "",
      weeklySlots: [{ weekday: 1, start: "", end: "21:" }],
      dateOverrides: [{ date: "", slots: [] }],
    };
    expect(storeDraft("a", JSON.stringify(draft))).toBe(true);
    expect(readDraft("b")).toBeNull();
    expect(readDraft("a")).toEqual(draft);
    storeDraft("a", null);
    expect(readDraft("a")).toBeNull();
    storeDraft("a", "{");
    expect(readDraft("a")).toBeNull();
  });
  it("存储被禁用时仍可继续编辑", () => {
    vi.stubGlobal("sessionStorage", undefined);
    expect(storeDraft("a", "{}")).toBe(false);
    expect(readDraft("a")).toBeNull();
  });
});
