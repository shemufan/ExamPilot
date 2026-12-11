import { computed, ref, watch } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";
import { setNearestExam, usePreferences } from "./preferences";
import { useSession } from "./session";
import { browserState } from "./storage";

export type Course = components["schemas"]["Course"];
type CourseList = components["schemas"]["CourseList"];
const selectedId = browserState(
  "ep-demo-course",
  "",
  mockEnabled ? "localStorage" : undefined,
);
function demoExam(days: number) {
  const date = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date(Date.now() + days * 86400000));
  return date + "T09:00:00+08:00";
}
const courses = browserState<Course[]>(
  "ep-demo-courses",
  mockEnabled
    ? [
        {
          id: "os",
          name: "操作系统",
          description: "进程同步、信号量和死锁",
          examAt: demoExam(12),
          priority: 5,
          revision: 1,
          diagnosticDecision: "undecided",
        },
        {
          id: "cn",
          name: "计算机网络",
          description: "可靠传输、滑动窗口和拥塞控制",
          examAt: demoExam(17),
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
let requestNumber = 0;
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
  requestNumber++;
  loading.value = false;
  courses.value = [];
  selectedId.value = "";
  error.value = "";
}

const { user: sessionUser } = useSession();
watch(
  () => sessionUser.value?.id,
  (nextId, prevId) => {
    if (mockEnabled) return;
    if (!nextId) {
      clearCourses();
      return;
    }
    if (prevId !== nextId) {
      clearCourses();
    }
  },
  { flush: "sync" },
);

export function useCourses() {
  const { preferences } = usePreferences();
  const select = (id: string) => {
    selectedId.value = id;
  };
  const refresh = async () => {
    if (mockEnabled || loading.value) return;
    const request = ++requestNumber;
    loading.value = true;
    error.value = "";
    try {
      const response = await apiClient.get<CourseList>("/courses");
      if (request === requestNumber) courses.value = response.items;
    } catch (cause) {
      if (request !== requestNumber) return;
      if (cause instanceof ApiError && cause.status === 401) {
        courses.value = [];
        selectedId.value = "";
        error.value = "请先登录后查看课程。";
      } else {
        error.value = cause instanceof Error ? cause.message : "无法读取课程。";
      }
    } finally {
      if (request === requestNumber) loading.value = false;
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
