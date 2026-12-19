import { describe, it, expect } from "vitest";
import {
  normalizedRegion,
  regionStyle,
} from "../../src/features/learning/regions";
import {
  calendarSlotHeights,
  examEvents,
  firstStudyDay,
  pendingFirst,
  splitHistoryTasks,
  taskPageForIndex,
  taskRecordPage,
} from "../../src/features/plan/calendarDisplay";
describe("PDF 框选", () => {
  it("反向拖动和越界拖动使用页内相对位置", () => {
    const region = normalizedRegion(
      2,
      { x: 0.75, y: 0.5 },
      { x: 0.25, y: -0.1 },
    );
    expect(region).toEqual({ page: 2, x: 0.25, y: 0, width: 0.5, height: 0.5 });
    expect(regionStyle(region)).toEqual({
      left: "25%",
      top: "0%",
      width: "50%",
      height: "50%",
    });
  });
  it("保留第一处标注，后续标注可以跨页", () => {
    const regions = [3, 1, 3].map((page) =>
      normalizedRegion(page, { x: 0.5, y: 0.6 }, { x: 1.2, y: 1.1 }),
    );
    expect(regions.map((r) => r.page)).toEqual([3, 1, 3]);
    expect(regions[0].width).toBe(0.5);
  });
});
describe("复习日历", () => {
  const rows = [
    { start: "2026-12-10T14:00:00+08:00", done: true },
    { start: "2026-12-18T08:00:00+08:00", done: false },
    { start: "2026-12-16T08:00:00+08:00", done: false },
  ];
  it("首日按最早未完成任务选择，没有则回到今天", () => {
    expect(firstStudyDay(rows)).toEqual(new Date(rows[2].start));
    const today = new Date();
    expect(firstStudyDay(rows.slice(0, 1), today)).toEqual(today);
    expect(firstStudyDay([], today)).toEqual(today);
  });
  it("完成项排在最后，不改变源数据与分组内顺序", () => {
    const sorted = pendingFirst(rows, (t) => t.done);
    expect(sorted).toEqual([rows[1], rows[2], rows[0]]);
    expect(rows[0].done).toBe(true);
  });
  it("已完成任务归入历史记录，不进入待执行日历", () => {
    const { scheduled, history } = splitHistoryTasks(rows, (t) => t.done);
    expect(scheduled).toEqual([rows[1], rows[2]]);
    expect(history).toEqual([rows[0]]);
    expect(rows).toHaveLength(3);
  });
  it("61 项任务按每页 10 项分页，最后一页仅一项", () => {
    const tasks = Array.from({ length: 61 }, (_, i) => i + 1);
    const pages = Array.from({ length: 7 }, (_, i) =>
      taskRecordPage(tasks, i + 1),
    );
    expect(pages.map((p) => p.items.length)).toEqual([
      10, 10, 10, 10, 10, 10, 1,
    ]);
    expect(pages.flatMap((p) => p.items)).toEqual(tasks);
    expect(pages[6]).toEqual({ page: 7, pages: 7, total: 61, items: [61] });
  });
  it("按筛选排序后的索引定位任务，末页清空时退回有效页", () => {
    const source = Array.from({ length: 12 }, (_, i) => ({
      key: i,
      done: i === 0,
    }));
    const pending = pendingFirst(source, (t) => t.done).filter((t) => !t.done);
    expect(taskPageForIndex(pending.findIndex((t) => t.key === 10))).toBe(1);
    const target = taskPageForIndex(pending.findIndex((t) => t.key === 11));
    expect(taskRecordPage(pending, target).items).toEqual([source[11]]);
    expect(taskRecordPage(pending.slice(0, 10), target).page).toBe(1);
    expect(taskRecordPage([], target)).toEqual({
      page: 1,
      pages: 1,
      total: 0,
      items: [],
    });
  });
  it("每门有考试时间的课程显示一个一小时标记，支持跨日", () => {
    const events = examEvents([
      { id: "1", name: "数据库", examAt: "2026-12-18T23:30:00+08:00" },
      { id: "2", name: "计算机网络", examAt: rows[2].start },
      { id: "3", name: "数学", examAt: null },
    ]);
    expect(events.map((e) => e.title)).toEqual([
      "数据库考试",
      "计算机网络考试",
    ]);
    for (const event of events) {
      expect(Date.parse(event.end) - Date.parse(event.start)).toBe(3600000);
      expect(event.editable).toBe(false);
    }
  });
});

describe("短任务日历行高", () => {
  const at = (time: string) => "2026-12-20T" + time + ":00";
  it("keeps consecutive ten-minute tasks readable without growing unrelated rows", () => {
    const tasks = ["09:00", "09:10", "09:20"].map((t, i) => ({
      start: at(t),
      end: at(["09:10", "09:20", "09:30"][i]),
    }));
    const heights = calendarSlotHeights(tasks, null);
    expect(heights[18] / 3).toBeGreaterThanOrEqual(58);
    expect(heights[17]).toBe(36);
    expect(heights[19]).toBe(36);
  });
  it("reserves space across a half hour boundary and ignores tasks outside the view", () => {
    const tasks = [{ start: at("09:25"), end: at("09:35") }];
    expect(calendarSlotHeights(tasks, null).slice(18, 20)).toEqual([174, 174]);
    expect(
      calendarSlotHeights(tasks, {
        start: Date.parse(at("10:00")),
        end: Date.parse(at("11:00")),
      })[18],
    ).toBe(36);
  });
});
