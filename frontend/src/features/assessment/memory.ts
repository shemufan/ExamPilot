import { computed, ref, watch } from "vue";
import { useCourses } from "../../workspace/courses";
import { useSession } from "../../workspace/session";
import { mockEnabled } from "../../api";
import type { components } from "../../types/api.generated";
import { listMastery } from "./api";
import { listKnowledge } from "../materials/data";

type S = components["schemas"];
export type ReviewOptions = { breaks: boolean; quiz: boolean; spaced: boolean };
type ReviewState = {
  options: ReviewOptions;
  papers: Record<
    string,
    { points: string[]; submitted?: string; taskKey?: string }
  >;
  dismissed: string[];
};
const { user } = useSession();
const storageId = computed(() => "ep-review-v1:" + (user.value?.id ?? "guest"));
function read(): ReviewState {
  const empty = {
    options: { breaks: true, quiz: true, spaced: true },
    papers: {},
    dismissed: [],
  };
  try {
    return {
      ...empty,
      ...JSON.parse(localStorage.getItem(storageId.value) ?? "{}"),
    };
  } catch {
    return empty;
  }
}
const state = ref(read());
watch(
  storageId,
  () => {
    state.value = read();
  },
  { flush: "sync" },
);
function persist() {
  try {
    localStorage.setItem(storageId.value, JSON.stringify(state.value));
  } catch {
    /* Browser storage may be disabled. */
  }
}
export const reviewOptions = computed(() => state.value.options);
export function saveOptions(opts: ReviewOptions) {
  state.value.options = { ...opts };
  persist();
}
export function planningInstruction(instruction?: string) {
  const { breaks, spaced } = reviewOptions.value;
  const result = [
    instruction?.trim(),
    !breaks && "关闭自动休息",
    !spaced && "关闭智能间隔复习",
  ]
    .filter(Boolean)
    .join("\n");
  if (result.length > 1000)
    throw new Error("排程偏好和要求合计超过 1000 字，请缩短要求。");
  return result;
}
export function completedQuiz(taskKey: string) {
  return Object.values(state.value.papers).some(
    (p) => p.submitted && p.taskKey === taskKey,
  );
}
export function rememberPaper(
  id: string,
  pointIds: string[],
  submitted?: string,
  taskKey?: string,
) {
  state.value.papers = Object.fromEntries(
    Object.entries({
      ...state.value.papers,
      [id]: {
        points: pointIds,
        submitted,
        taskKey: taskKey ?? state.value.papers[id]?.taskKey,
      },
    }).slice(-200),
  );
  persist();
}
export function isLearningQuiz(id: string) {
  return Object.hasOwn(state.value.papers, id);
}
export function dismiss(key: string) {
  state.value.dismissed = [...state.value.dismissed.slice(-99), key];
  persist();
}
export function intervalDays(score: number, count: number) {
  const days = score < 60 ? 1 : score < 80 ? 2 : score < 90 ? 4 : 7;
  return count === 1 ? Math.min(days, 3) : days;
}
export function memory(
  score: number,
  count: number,
  at: string,
  now = Date.now(),
) {
  const days = intervalDays(score, count);
  const elapsed = Math.max(0, (now - Date.parse(at)) / 86400000);
  // Smooth a tiny sample toward a neutral prior. Retention is an estimate, not a grade.
  const estimated = Math.round(
    ((score * count + 60) / (count + 1)) * Math.pow(0.8, elapsed / days),
  );
  return { estimated, due: Date.parse(at) + days * 86400000 };
}
export function dateLabel(time: number) {
  return new Date(time).toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    timeZone: "Asia/Shanghai",
  });
}
export function resultLink(course: string, result: string) {
  return { path: "/assessment", query: { course, result } };
}
export const reviewRevision = ref(0);
export function reviewBeforeExam(
  due: number,
  examAt?: string | null,
  now = Date.now(),
) {
  if (!examAt) return Math.max(due, now);
  const exam = Date.parse(examAt);
  if (exam <= now) return null;
  return Math.min(Math.max(now, due), Math.max(now, exam - 86400000));
}
async function readCourse(
  course: string,
  plan: S["PlanVersion"] | null,
  examAt?: string | null,
) {
  const [mastery, points] = await Promise.all([
    listMastery(course),
    listKnowledge(course),
  ]);
  const titles = new Map(
    points.filter((p) => p.included).map((p) => [p.id, p.title]),
  );
  const tasks =
    plan?.tasks
      .filter(
        (t) =>
          t.courseId === course &&
          t.status !== "completed" &&
          t.kind !== "optional_diagnostic",
      )
      .sort((a, b) => Date.parse(a.startAt) - Date.parse(b.startAt)) ?? [];
  return mastery.flatMap((m) => {
    const id = m.knowledgePointId,
      title = titles.get(id);
    if (!title || m.measuredScore === null || !m.measuredAt || !m.sampleCount)
      return [];
    const paper = Object.entries(state.value.papers)
      .reverse()
      .find(
        ([, item]) =>
          item.submitted === m.measuredAt && item.points.includes(id),
      )?.[0];
    const task = tasks.find((t) => t.knowledgePointIds.includes(id));
    const { estimated, due: ideal } = memory(
      m.measuredScore,
      m.sampleCount,
      m.measuredAt,
    );
    const due = reviewBeforeExam(ideal, examAt);
    if (due === null) return [];
    const key = [
      id,
      m.measuredAt,
      task?.taskKey ?? "-",
      task?.startAt ?? "-",
    ].join("/");
    const finished = plan?.tasks.some(
      (t) => t.status === "completed" && t.knowledgePointIds.includes(id),
    );
    const suggest =
      reviewOptions.value.spaced &&
      !!plan &&
      !!examAt &&
      plan.courseIds.includes(course) &&
      !state.value.dismissed.includes(key) &&
      (task
        ? !task.fixedStartAt &&
          task.status === "not_started" &&
          task.executionState === "valid" &&
          dateLabel(Date.parse(task.startAt)) !== dateLabel(due)
        : finished && m.measuredScore < 80 && ideal < Date.parse(examAt));
    return [
      {
        id,
        title,
        key,
        course,
        paper,
        task,
        estimated,
        due,
        score: m.measuredScore,
        correct: Math.round((m.measuredScore * m.sampleCount) / 100),
        total: m.sampleCount,
        suggest,
      },
    ];
  });
}
export type MemoryRow = Awaited<ReturnType<typeof readCourse>>[number];
export function useMemory(
  getPlan: () => S["PlanVersion"] | null | undefined,
  getCourses?: () => string[],
) {
  const { courses } = useCourses();
  const rows = ref<MemoryRow[]>([]),
    error = ref("");
  watch(
    [
      getPlan,
      () => getCourses?.().join(","),
      () => courses.value.map((c) => c.examAt).join(","),
      reviewRevision,
      storageId,
      reviewOptions,
    ],
    async (_, __, cleanup) => {
      let active = true;
      cleanup(() => {
        active = false;
      });
      const plan = getPlan() ?? null;
      rows.value = [];
      error.value = "";
      if (mockEnabled || !user.value) return;
      const ids = getCourses?.() ?? plan?.courseIds ?? [];
      const results = await Promise.allSettled(
        ids.map((id) =>
          readCourse(id, plan, courses.value.find((c) => c.id === id)?.examAt),
        ),
      );
      if (!active) return;
      if (results.some((r) => r.status === "rejected"))
        error.value = "部分课程的记忆状态暂时无法读取。";
      rows.value = results
        .flatMap((r) => (r.status === "fulfilled" ? r.value : []))
        .sort((a, b) => a.due - b.due);
    },
    { immediate: true },
  );
  return { rows, error };
}
