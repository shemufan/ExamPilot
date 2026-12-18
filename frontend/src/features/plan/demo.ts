import { mockEnabled } from "../../api";
import { browserState } from "../../workspace/storage";

export type CalendarTask = {
  key: string;
  title: string;
  courseId: string;
  start: string;
  end: string;
  required: boolean;
  done: boolean;
  executionState?: "valid" | "needs_adjustment" | "unavailable";
  kind?: "review" | "practice" | "optional_diagnostic";
  priority?: number;
  reason?: string;
  dependencyTaskKeys?: string[];
  estimatedMinutes?: number;
  overdue?: boolean;
};
const storage = mockEnabled ? "localStorage" : undefined;
export const currentTasks = browserState<CalendarTask[]>(
  "ep-demo-current-tasks",
  [],
  storage,
);
export const draft = browserState<CalendarTask[] | null>(
  "ep-demo-plan-draft",
  mockEnabled && !currentTasks.value.length ? initialDemoDraft() : null,
  storage,
);
export const version = browserState("ep-demo-plan-version", 0, storage);

export function taskStats(tasks: CalendarTask[]) {
  const required = tasks.filter((task) => task.required);
  const completed = required.filter((task) => task.done).length;
  return {
    required: required.length,
    completed,
    percent: required.length
      ? Math.round((completed / required.length) * 100)
      : null,
  };
}

export function validateDraft(tasks: CalendarTask[], dailyMinutes: number) {
  if (
    !Number.isFinite(dailyMinutes) ||
    dailyMinutes < 15 ||
    dailyMinutes > 720
  ) {
    return ["每日时长须在 15 至 720 分钟之间。"];
  }
  const days = new Map<string, number>();
  const issues: string[] = [];
  const sorted = [...tasks].sort(
    (a, b) => Date.parse(a.start) - Date.parse(b.start),
  );
  for (const [index, task] of sorted.entries()) {
    const start = Date.parse(task.start);
    const end = Date.parse(task.end);
    const day = task.start.slice(0, 10);
    if (
      !Number.isFinite(start) ||
      !Number.isFinite(end) ||
      end <= start ||
      day !== task.end.slice(0, 10)
    ) {
      issues.push(task.title + " 的时段无效或跨日，请调整开始时间。");
      continue;
    }
    if (
      sorted
        .slice(0, index)
        .some((previous) => Date.parse(previous.end) > start)
    )
      issues.push(task.title + " 与其他任务重叠。");
    days.set(day, (days.get(day) ?? 0) + (end - start) / 60000);
  }
  for (const [day, minutes] of days) {
    if (minutes > dailyMinutes)
      issues.push(
        day +
          " 计划时长 " +
          minutes +
          " 分钟，超出上限 " +
          dailyMinutes +
          " 分钟。",
      );
  }
  return issues;
}

export function demoDraft(now = new Date()): CalendarTask[] {
  const day = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(now);
  if (currentTasks.value.length)
    return currentTasks.value.map((task) => ({ ...task }));
  return [
    {
      key: "review-os",
      title: "进程同步与信号量",
      courseId: "os",
      start: day + "T09:00:00+08:00",
      end: day + "T10:00:00+08:00",
      required: true,
      done: false,
    },
    {
      key: "review-cn",
      title: "滑动窗口与可靠传输",
      courseId: "cn",
      start: day + "T10:30:00+08:00",
      end: day + "T11:20:00+08:00",
      required: true,
      done: false,
    },
    {
      key: "diagnostic-os",
      title: "自选诊断",
      courseId: "os",
      start: day + "T19:00:00+08:00",
      end: day + "T19:10:00+08:00",
      required: false,
      done: false,
    },
  ];
}

function initialDemoDraft(): CalendarTask[] {
  const today = new Date();
  const first = demoDraft(today);
  const format = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
  const extra = [
    ["os", "死锁检测与避免", "10:00", "11:05"],
    ["cn", "拥塞控制复习", "14:00", "14:45"],
    ["os", "内存管理总览", "09:30", "10:15"],
    ["cn", "可靠传输回顾", "16:00", "16:40"],
  ] as const;
  return [
    ...first,
    ...extra.map(([courseId, title, start, end], index) => {
      const offset = new Date(today.getTime() + (index + 1) * 86400000);
      const day = format.format(offset);
      return {
        key: "demo-review-" + index,
        title,
        courseId,
        start: day + "T" + start + ":00+08:00",
        end: day + "T" + end + ":00+08:00",
        required: true,
        done: false,
      };
    }),
  ];
}

export function adjustTaskStart(task: CalendarTask, time: string) {
  if (!time) return;
  const minutes = (Date.parse(task.end) - Date.parse(task.start)) / 60000;
  if (!Number.isFinite(minutes) || minutes <= 0) return;
  task.start = task.start.slice(0, 10) + "T" + time + ":00+08:00";
  task.end =
    new Date(Date.parse(task.start) + minutes * 60000 + 8 * 3600000)
      .toISOString()
      .slice(0, 19) + "+08:00";
}

export function confirmDemoDraft(dailyMinutes: number) {
  if (!draft.value) return false;
  if (validateDraft(draft.value, dailyMinutes).length) return false;
  currentTasks.value = draft.value.map((task) => ({
    ...task,
    done:
      currentTasks.value.find((current) => current.key === task.key)?.done ??
      task.done,
  }));
  draft.value = null;
  version.value++;
  return true;
}
