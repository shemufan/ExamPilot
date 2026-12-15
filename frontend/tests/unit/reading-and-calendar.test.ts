import { describe, it, expect } from "vitest";
import {
  normalizedRegion,
  regionStyle,
} from "../../src/features/learning/regions";
import {
  examEvents,
  firstStudyDay,
  pendingFirst,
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
