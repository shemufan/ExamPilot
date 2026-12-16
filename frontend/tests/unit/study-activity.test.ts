import { afterEach, describe, expect, it, vi } from "vitest";
import {
  clearNoteDraftActivity,
  formatRelativeTime,
  getNoteDraftActivity,
  recentReading,
  recentStudyActivities,
  recordStudyActivity,
  rememberReading,
  saveNoteDraftActivity,
} from "../../src/workspace/readingPosition";
import { clearSession, useSession } from "../../src/workspace/session";

function signIn(id: string) {
  useSession().user.value = { id, username: id, nickname: id, revision: 1 };
}

afterEach(clearSession);

describe("学习位置与续学活动记录", () => {
  it("记录阅读进度元数据并按最近阅读排序", () => {
    signIn("student-a");
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-16T10:00:00Z"));
      rememberReading("c1", "m1", 5, {
        fileName: "计组讲义.pdf",
        pageCount: 30,
      });
      vi.setSystemTime(new Date("2026-12-16T10:15:00Z"));
      rememberReading("c2", "m2", 12, {
        fileName: "OS实验.pdf",
        pageCount: 24,
      });

      expect(recentReading("c1")).toMatchObject({
        material: "m1",
        page: 5,
        fileName: "计组讲义.pdf",
        pageCount: 30,
      });
      const rows = recentStudyActivities();
      expect(rows.map((r) => r.courseId)).toEqual(["c2", "c1"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("保存、读取、清理未保存笔记草稿并在切换账号时隔离", () => {
    signIn("student-a");
    saveNoteDraftActivity({
      courseId: "c1",
      materialId: "m1",
      fileName: "计组讲义.pdf",
      page: 8,
      quote: "",
      text: "流水线数据冒险的旁路转发条件",
    });
    expect(getNoteDraftActivity()).toMatchObject({
      courseId: "c1",
      materialId: "m1",
      page: 8,
      text: "流水线数据冒险的旁路转发条件",
    });
    signIn("student-b");
    expect(getNoteDraftActivity()).toBeUndefined();
    signIn("student-a");
    clearNoteDraftActivity("m1");
    expect(getNoteDraftActivity()).toBeUndefined();
  });

  it("按时间倒序保留最近学习活动并去重同目标", () => {
    signIn("student-c");
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-16T08:00:00Z"));
      recordStudyActivity({
        type: "assessment_done",
        courseId: "c1",
        assessmentId: "a1",
        wrongCount: 3,
        score: 70,
        at: Date.now(),
      });
      vi.setSystemTime(new Date("2026-12-16T08:10:00Z"));
      recordStudyActivity({
        type: "assessment_done",
        courseId: "c1",
        assessmentId: "a1",
        wrongCount: 1,
        score: 90,
        at: Date.now(),
      });
      const items = recentStudyActivities("c1");
      expect(items).toHaveLength(1);
      expect(items[0].type === "assessment_done" && items[0].wrongCount).toBe(
        1,
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it("格式化相对时间文本（含刚刚、分钟前、今天、昨天）", () => {
    const now = Date.parse("2026-12-16T12:00:00Z"); // 20:00 Asia/Shanghai
    expect(formatRelativeTime(now - 20_000, now)).toBe("刚刚");
    expect(formatRelativeTime(now - 15 * 60_000, now)).toBe("15 分钟前");
    expect(formatRelativeTime(now - 3 * 3_600_000, now)).toBe("今天 17:00");
    expect(formatRelativeTime(now - 24 * 3_600_000, now)).toBe("昨天 20:00");
  });
});
