import { computed, ref, watch } from "vue";
import { mockEnabled } from "../api";
import { ApiError, createApiClient } from "../api/client";
import type { components } from "../types/api.generated";
import { setNearestExam, usePreferences } from "./preferences";
import { browserState } from "./storage";

export type Course = components["schemas"]["Course"];
type CourseList = components["schemas"]["CourseList"];
const client = createApiClient(false);
const selectedId = browserState(
  "ep-demo-course",
  "",
  mockEnabled ? "localStorage" : undefined,
);
const courses = browserState<Course[]>(
  "ep-demo-courses",
  mockEnabled
    ? [
        {
          id: "os",
          name: "操作系统",
          description: "进程同步、信号量和死锁",
          examAt: null,
          priority: 5,
          revision: 1,
          diagnosticDecision: "undecided",
        },
        {
          id: "cn",
          name: "计算机网络",
          description: "可靠传输、滑动窗口和拥塞控制",
          examAt: null,
          priority: 4,
          revision: 1,
          diagnosticDecision: "undecided",
        },
      ]
    : [],
  mockEnabled ? "localStorage" : undefined,
);
const selected = computed(
  () =>
    courses.value.find((course) => course.id === selectedId.value) ??
    courses.value[0],
);
const error = ref("");
const loading = ref(false);
const now = ref(new Date());
export const updateExamClock = () => {
  now.value = new Date();
};

export function daysToExam(examAt: string, now = new Date()) {
  const dateOnly = (value: Date) =>
    new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(
      value,
    );
  return (
    (Date.parse(dateOnly(new Date(examAt))) - Date.parse(dateOnly(now))) /
    86400000
  );
}

const examDays = computed(() => {
  const upcoming = courses.value
    .flatMap((course) =>
      course.examAt ? [daysToExam(course.examAt, now.value)] : [],
    )
    .filter((days) => days >= 0);
  return upcoming.length ? Math.min(...upcoming) : null;
});
watch(examDays, setNearestExam, { immediate: true, flush: "sync" });

export function clearCourses() {
  if (mockEnabled) return;
  courses.value = [];
  selectedId.value = "";
  error.value = "";
}

export function useCourses() {
  const { preferences } = usePreferences();
  const select = (id: string) => {
    selectedId.value = id;
  };
  const refresh = async () => {
    if (mockEnabled || loading.value) return;
    loading.value = true;
    error.value = "";
    try {
      courses.value = (await client.get<CourseList>("/courses")).items;
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) {
        clearCourses();
      } else {
        error.value = cause instanceof Error ? cause.message : "无法读取课程。";
      }
    } finally {
      loading.value = false;
    }
  };
  function addExample(name: string, date: string) {
    const title = name.trim();
    if (!mockEnabled || !title) return;
    const id = crypto.randomUUID();
    courses.value = [
      ...courses.value,
      {
        id,
        name: title,
        description: "本地演示课程",
        examAt: date ? date + ":00+08:00" : null,
        priority: 3,
        revision: 1,
        diagnosticDecision: "undecided",
      },
    ];
    select(id);
  }
  const sprintSuggested = computed(
    () =>
      examDays.value !== null && examDays.value <= preferences.value.sprintDays,
  );
  return {
    courses,
    selected,
    select,
    refresh,
    addExample,
    error,
    loading,
    examDays,
    sprintSuggested,
  };
}
