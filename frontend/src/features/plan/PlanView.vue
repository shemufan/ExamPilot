<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import {
  chooseDraft,
  pastVersions,
  nextView,
  moveStart,
} from "./planNavigation";
import { taskReading as readingLink } from "../../workspace/studyLinks";
import { useRoute, useRouter } from "vue-router";
import {
  examEvents,
  firstStudyDay,
  pendingFirst,
  splitHistoryTasks,
  taskPageForIndex,
  taskRecordPage,
} from "./calendarDisplay";
import FullCalendar from "@fullcalendar/vue3";
import dayGrid from "@fullcalendar/daygrid";
import timeGrid from "@fullcalendar/timegrid";
import interaction from "@fullcalendar/interaction";
import { Clock, Setting, ArrowLeft, ArrowRight } from "@element-plus/icons-vue";
import type { CalendarOptions, DatesSetArg } from "@fullcalendar/core";
import {
  Calendar,
  Lock,
  Refresh,
  Timer,
  Warning,
} from "@element-plus/icons-vue";
import zhCn from "@fullcalendar/core/locales/zh-cn";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { canStudy, taskBadgeTone, taskLabel } from "../../workspace/studyLinks";
import { createManualAdjustmentDraft } from "./api";
import { manualPreview } from "./manualPreview";
import AppSelect from "../../components/AppSelect.vue";
import TaskUndoToast from "../../components/TaskUndoToast.vue";
import { useCourses } from "../../workspace/courses";
import {
  describeJob,
  formatConflictCode,
  formatTaskReasons,
  formatPlanImpactReasons,
  formatUnscheduledReason,
  formatUserError,
} from "../../workspace/jobPresentation";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";
import { notifyJobSubmitted, getJob, retryJob } from "../materials/data";
import { getAvailability } from "../availability/data";
import { checkPlanningTime } from "./planningTime";
import {
  consentCoversCourses,
  listActiveConsentsByPurpose,
} from "../consents/data";
import ConsentAction from "../consents/ConsentAction.vue";
import {
  confirmPlanDraft,
  getCurrentPlan,
  getPlanDraft,
  getPlanVersion,
  listPlanDrafts,
  listPlanVersions,
  patchPlanDraft,
  rejectPlanDraft,
  requestInitialPlan,
  requestReplan,
  updateTaskProgress,
} from "./api";
import {
  adjustTaskStart,
  confirmDemoDraft,
  currentTasks,
  demoDraft,
  draft,
  validateDraft,
  version,
  type CalendarTask,
} from "./demo";

type Schema = components["schemas"];
const { courses, selected, select, refresh: loadCourses } = useCourses();
const router = useRouter();
const route = useRoute();
const expandedTasks = ref(false);
const remote = ref<Schema["PlanVersion"] | null>(null);
const remoteDraft = ref<Schema["PlanDraft"] | null>(null);
const remoteVersions = ref<Schema["PlanVersionSummary"][]>([]);
const calendarRef = ref<InstanceType<typeof FullCalendar> | null>(null);
const showCompletedHistory = ref(false);
const planCourseIds = ref<string[]>([]);
const planConsentReady = ref<boolean | null>(null);
const consentCheckFailed = ref(false);
const activePlanConsents = ref<Schema["ModelConsent"][]>([]);
const consentRecovery = ref(false);
const viewingHistory = ref<Schema["PlanVersion"] | null>(null);
const pendingJobId = ref("");
const failedJob = ref<Schema["FailedJob"] | null>(null);
const availability = ref<Schema["Availability"] | null>(null);
const checkingTime = ref(false);
const timeError = ref("");
const checkedAt = ref(Date.now());
const pendingJobStatus = ref("");
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const dailyMinutes = browserState(
  "ep-demo-daily-minutes",
  180,
  mockEnabled ? "localStorage" : undefined,
);
const showDraft = ref(mockEnabled && draft.value !== null);
const editTaskKey = ref("");
const editDay = ref("");
const editTime = ref("");
const editableTasks = computed(() =>
  (remoteDraft.value?.tasks ?? []).filter(
    (task) => task.status !== "completed",
  ),
);
const issues = computed(() =>
  draft.value ? validateDraft(draft.value, dailyMinutes.value) : [],
);

function mapStudyTasks(tasks: Schema["StudyTask"][]): CalendarTask[] {
  return tasks.map((item) => ({
    key: item.taskKey,
    title: item.title,
    start: item.startAt,
    end: item.endAt,
    courseId: item.courseId,
    done: item.status === "completed",
    required: item.required,
    executionState: item.executionState,
  }));
}

const confirmedTasks = computed<CalendarTask[]>(() =>
  mockEnabled
    ? currentTasks.value
    : mapStudyTasks((viewingHistory.value ?? remote.value)?.tasks ?? []),
);

const visible = computed(() => {
  if (mockEnabled) {
    return showDraft.value && draft.value ? draft.value : confirmedTasks.value;
  }
  if (showDraft.value && remoteDraft.value) {
    return mapStudyTasks(remoteDraft.value.tasks);
  }
  return confirmedTasks.value;
});
const calendarTasks = computed(
  () => splitHistoryTasks(visible.value, (task) => task.done).scheduled,
);
const selectedPlanCourses = computed(() =>
  courses.value.filter((course) => planCourseIds.value.includes(course.id)),
);
const availabilityLink = computed(() => ({
  path: "/availability",
  query: {
    planCourse: planCourseIds.value,
    panel: panel.value === "planning" ? "planning" : undefined,
  },
}));
const timeIssue = computed(() =>
  availability.value && selectedPlanCourses.value.length
    ? checkPlanningTime(
        availability.value,
        selectedPlanCourses.value,
        checkedAt.value,
      )
    : null,
);
const timeBlocked = computed(
  () => checkingTime.value || !!timeError.value || !!timeIssue.value?.blocked,
);
async function checkTime() {
  if (mockEnabled || checkingTime.value) return false;
  checkingTime.value = true;
  timeError.value = "";
  try {
    availability.value = await getAvailability();
    checkedAt.value = Date.now();
    return !timeIssue.value?.blocked;
  } catch (cause) {
    availability.value = null;
    timeError.value = formatError(cause, "无法读取学习时段，请重新检查。");
    return false;
  } finally {
    checkingTime.value = false;
  }
}
const legend = computed(() =>
  courses.value.filter((c) =>
    calendarTasks.value.some((t) => t.courseId === c.id),
  ),
);
const initialScope = computed(() => {
  const saved = route.query.planCourse;
  if (saved) return [saved].flat().filter((id): id is string => !!id);
  return remote.value?.courseIds ?? [];
});
watch(
  [courses, initialScope],
  ([items, scope], previous) => {
    const available = new Set(items.map((course) => course.id));
    const ids =
      scope.length && (previous?.[1] !== scope || !planCourseIds.value.length)
        ? scope
        : planCourseIds.value;
    planCourseIds.value = [...new Set(ids.filter((id) => available.has(id)))];
    if (!planCourseIds.value.length && items.length) {
      const initial =
        items.find((course) => course.id === selected.value?.id) ?? items[0];
      if (initial) planCourseIds.value = [initial.id];
    }
  },
  { immediate: true },
);
const alternativePlanConsent = computed(() => {
  if (planConsentReady.value !== false) return null;
  const available = new Set(courses.value.map((course) => course.id));
  return (
    activePlanConsents.value.find(
      (item) =>
        item.courseIds.length > 0 &&
        item.courseIds.every((id) => available.has(id)) &&
        !consentCoversCourses(item, planCourseIds.value),
    ) ?? null
  );
});
function formatPlanCourseNames(ids: string[]) {
  return ids
    .map(
      (id) =>
        courses.value.find((course) => course.id === id)?.name ??
        id.slice(0, 8),
    )
    .join("、");
}
function applyPlanConsentScope(ids: string[]) {
  planCourseIds.value = [...ids];
}
let consentCheckSeq = 0;
async function checkPlanConsent(courseIds: string[]) {
  const seq = ++consentCheckSeq;
  planConsentReady.value = null;
  consentCheckFailed.value = false;
  if (mockEnabled || !courseIds.length) return;
  try {
    const items = await listActiveConsentsByPurpose("plan_generation");
    if (seq !== consentCheckSeq) return;
    activePlanConsents.value = items;
    const matched = items.find((item) => consentCoversCourses(item, courseIds));
    planConsentReady.value = Boolean(matched);
  } catch {
    if (seq === consentCheckSeq) consentCheckFailed.value = true;
  }
}

watch(
  planCourseIds,
  (ids) => {
    failedJob.value = null;
    if (consentRecovery.value) {
      consentRecovery.value = false;
      error.value = "";
    }
    void checkPlanConsent(ids);
  },
  { deep: true, immediate: true },
);

const hasDraft = computed(() =>
  mockEnabled ? !!draft.value : !!remoteDraft.value,
);
const canPublish = computed(
  () =>
    !busy.value &&
    (mockEnabled
      ? !!draft.value && !issues.value.length
      : !!remoteDraft.value?.canConfirm && !remoteDraft.value.stale),
);
const calendarRange = ref<{ start: number; end: number } | null>(null);
const focusedKey = ref("");
const taskListFilter = ref<"all" | "pending" | "completed">("all");
const filteredRemoteTasks = computed(() =>
  pendingFirst(
    remote.value?.tasks ?? [],
    (t) => t.status === "completed",
  ).filter((task) => {
    if (taskListFilter.value === "pending") return task.status !== "completed";
    if (taskListFilter.value === "completed")
      return task.status === "completed";
    return true;
  }),
);
const sortedDetails = computed(() =>
  pendingFirst(visible.value, (t) => t.done),
);
const taskPage = ref(1);
const taskJump = ref<number | string>(1);
const recordPage = computed(() =>
  !mockEnabled && !showDraft.value && !viewingHistory.value && remote.value
    ? {
        current: true as const,
        ...taskRecordPage(filteredRemoteTasks.value, taskPage.value),
      }
    : {
        current: false as const,
        ...taskRecordPage(sortedDetails.value, taskPage.value),
      },
);
function goToTaskPage(page: number) {
  if (!Number.isInteger(page) || page < 1 || page > recordPage.value.pages)
    return;
  taskPage.value = page;
  taskJump.value = page;
}
watch(taskListFilter, () => goToTaskPage(1), { flush: "sync" });
watch(
  () => recordPage.value.pages,
  (pages) => {
    if (taskPage.value > pages) goToTaskPage(pages);
  },
);

function taskReading(task: Schema["StudyTask"]) {
  return readingLink(
    task,
    !viewingHistory.value && !showDraft.value ? remote.value?.id : undefined,
  );
}

watch(
  [
    () => route.query.task,
    () => {
      if (mockEnabled)
        return showDraft.value && draft.value ? draft.value : version.value;
      if (showDraft.value && remoteDraft.value)
        return "draft:" + remoteDraft.value.draftId;
      return (viewingHistory.value ?? remote.value)?.id;
    },
  ],
  async ([key]) => {
    focusedKey.value = "";
    goToTaskPage(1);
    const tasks = visible.value;
    const earliest = firstStudyDay(tasks);
    await nextTick();
    const requested =
      typeof key === "string" && !showDraft.value && !viewingHistory.value
        ? key
        : "";
    const target = tasks.find((item) => item.key === requested);
    const start = target ? new Date(target.start) : earliest;
    calendarRef.value?.getApi().gotoDate(start);
    selectedDay.value = start;
    if (target) await openCalendarTask(target.key);
    else if (requested && remote.value)
      notice.value = "当前计划中已找不到这项任务，请查看最新安排。";
  },
  { flush: "post", immediate: true },
);
async function openCalendarTask(key: string) {
  const task = visible.value.find((item) => item.key === key);
  if (!task) return;
  const isDiagnostic = mockEnabled
    ? task.key.startsWith("diagnostic-")
    : (showDraft.value && remoteDraft.value
        ? remoteDraft.value.tasks
        : (viewingHistory.value ?? remote.value)?.tasks
      )?.find((item) => item.taskKey === key)?.kind === "optional_diagnostic";
  if (isDiagnostic) {
    select(task.courseId);
    void router.push("/assessment");
    return;
  }
  if (
    !mockEnabled &&
    !showDraft.value &&
    !viewingHistory.value &&
    !filteredRemoteTasks.value.some((t) => t.taskKey === key)
  )
    taskListFilter.value = "all";
  if (task.done) showCompletedHistory.value = true;
  const index = recordPage.value.current
    ? filteredRemoteTasks.value.findIndex((item) => item.taskKey === key)
    : sortedDetails.value.findIndex((item) => item.key === key);
  goToTaskPage(taskPageForIndex(index));
  focusedKey.value = key;
  expandedTasks.value = true;
  await nextTick();
  const row = document.getElementById("plan-task-" + key);
  row?.scrollIntoView({ block: "nearest" });
  row?.focus({ preventScroll: true });
}
const weekSummary = computed(() => {
  const range = calendarRange.value;
  const tasks = range
    ? visible.value.filter(
        (task) =>
          Date.parse(task.start) >= range.start &&
          Date.parse(task.start) < range.end,
      )
    : [];
  const required = tasks.filter((task) => task.required);
  const finished = required.filter((task) => task.done).length;
  return {
    count: tasks.length,
    required: required.length,
    finished,
    percent: required.length
      ? Math.round((finished / required.length) * 100)
      : null,
    minutes: Math.round(
      tasks.reduce(
        (total, task) =>
          total + (Date.parse(task.end) - Date.parse(task.start)) / 60000,
        0,
      ),
    ),
  };
});
function updateCalendarRange({ view }: DatesSetArg) {
  if (
    calendarRange.value?.start !== +view.currentStart ||
    calendarRange.value?.end !== +view.currentEnd
  )
    calendarRange.value = { start: +view.currentStart, end: +view.currentEnd };
  viewType.value = view.type;
  calendarTitle.value = view.title;
  selectedDay.value = view.calendar.getDate();
  selectedKey.value = "";
  collapsedTask.value = "";
}

type Panel = "history" | "manual" | "settings" | "planning";
const dialog = ref<HTMLDialogElement>();
const panel = ref<Panel>("planning");
const panelTitle = computed(
  () =>
    ({
      history: "历史版本",
      manual: "手动改期",
      settings: "计划设置",
      planning: remote.value ? "重新规划" : "生成计划",
    })[panel.value],
);
const historyRows = computed(() =>
  pastVersions(remoteVersions.value, remote.value?.id),
);
const moveTasks = computed(
  () => remote.value?.tasks.filter((t) => t.status !== "completed") ?? [],
);
const moveTaskOptions = computed(() =>
  moveTasks.value.map((task) => ({ value: task.taskKey, label: task.title })),
);
const moveKey = ref(""),
  moveDay = ref(""),
  moveTime = ref("");
const moveTask = computed(() =>
  moveTasks.value.find((t) => t.taskKey === moveKey.value),
);
const moveStartAt = computed(() => moveStart(moveDay.value, moveTime.value));
const unchanged = computed(
  () =>
    moveTask.value &&
    Date.parse(moveTask.value.startAt) === Date.parse(moveStartAt.value),
);
const savedScope = ref<string[]>([]);
const blocked = computed(
  () => busy.value || loading.value || !!pendingJobId.value,
);
let submitMove: ReturnType<typeof manualPreview> | undefined;
function resetMove() {
  const task = moveTask.value;
  if (!task) return;
  moveDay.value = shanghaiDateFormat.format(new Date(task.startAt));
  moveTime.value = shanghaiTimeFormat.format(new Date(task.startAt));
}
function handleMoveTaskChange(nextKey: string) {
  moveKey.value = nextKey;
  resetMove();
}
async function openPanel(kind: Panel) {
  subset.value = "all";
  insertCourseIds.value = [];
  panel.value = kind;
  error.value = "";
  notice.value = "";
  savedScope.value = [...planCourseIds.value];
  if (kind === "manual") {
    submitMove = remote.value ? manualPreview(remote.value) : undefined;
    moveKey.value =
      moveTasks.value.find((t) => t.taskKey === chosenKey.value)?.taskKey ??
      moveTasks.value[0]?.taskKey ??
      "";
    resetMove();
  }
  await nextTick();
  dialog.value?.showModal();
}
function dismiss() {
  if (busy.value) return;
  consentRecovery.value = false;
  if (panel.value === "planning" || panel.value === "settings")
    planCourseIds.value = [...savedScope.value];
  error.value = "";
  dialog.value?.close();
}
function saveSettings() {
  dialog.value?.close();
  notice.value = "本次规划的课程范围已更新。";
}
function clearDraftLink() {
  if (route.query.draft === undefined && route.query.task === undefined) return;
  const query = { ...route.query };
  delete query.draft;
  delete query.task;
  void router.replace({ query });
}
function switchView(preview: boolean) {
  viewingHistory.value = null;
  showDraft.value = preview;
  expandedTasks.value = false;
  collapsedTask.value = "";
  taskListFilter.value = "all";
  showCompletedHistory.value = false;
  notice.value = "";
  error.value = "";
  clearDraftLink();
  dialog.value?.close();
}
async function previewMove() {
  const plan = remote.value,
    task = moveTask.value;
  if (
    !plan ||
    !submitMove ||
    !task ||
    blocked.value ||
    unchanged.value ||
    !moveDay.value ||
    !moveTime.value
  )
    return;
  if (Date.parse(moveStartAt.value) <= Date.now()) {
    error.value = "请选择未来的学习时间。";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    const updated = await submitMove(task.taskKey, moveStartAt.value);
    remoteDraft.value = updated;
    switchView(true);
    notice.value = updated.canConfirm
      ? "请核对调整后的时间，确认发布后生效。"
      : "请检查改期结果，当前计划仍然有效。";
    await nextTick();
    calendarRef.value?.getApi().gotoDate(moveDay.value);
    selectedDay.value = new Date(moveStartAt.value);
    selectedKey.value = task.taskKey;
  } catch (cause) {
    error.value = formatError(cause, "暂时无法预览改期，请检查学习时间。");
  } finally {
    busy.value = false;
  }
}

const views = { timeGridDay: "日", timeGridWeek: "周", dayGridMonth: "月" };
const viewType = ref(window.innerWidth < 700 ? "timeGridDay" : "timeGridWeek");
const collapsedTask = ref("");
const selectedDay = ref(new Date()),
  selectedKey = ref("");
const calendarTitle = ref("");
const periodName = computed(() => {
  const label = views[viewType.value as keyof typeof views];
  const now = Date.now(),
    range = calendarRange.value;
  return (
    (range && now >= range.start && now < range.end
      ? label === "日"
        ? "今"
        : "本"
      : "所选") + label
  );
});
const dateKey = (date: Date) => date.toLocaleDateString("sv-SE");
const isToday = computed(
  () => dateKey(selectedDay.value) === dateKey(new Date()),
);
const dayLabel = computed(() =>
  selectedDay.value.toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
  }),
);
const clock = (value: string) => new Date(value).toTimeString().slice(0, 5);
const dayTaskRows = computed(() =>
  visible.value
    .filter(
      (item) => dateKey(new Date(item.start)) === dateKey(selectedDay.value),
    )
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start))
    .map((item) => ({
      item,
      source:
        showDraft.value || viewingHistory.value
          ? undefined
          : remote.value?.tasks.find((t) => t.taskKey === item.key),
    })),
);
const dailyTasks = computed(() =>
  dayTaskRows.value.filter(({ item }) => !item.done),
);
const dailyHistory = computed(() =>
  dayTaskRows.value.filter(({ item }) => item.done),
);
const agendaGroups = computed(() => {
  const groups: {
    key: string;
    history: boolean;
    rows: typeof dayTaskRows.value;
  }[] = [];
  if (dailyTasks.value.length)
    groups.push({ key: "pending", history: false, rows: dailyTasks.value });
  if (showCompletedHistory.value && dailyHistory.value.length)
    groups.push({ key: "history", history: true, rows: dailyHistory.value });
  return groups;
});
const chosenKey = computed(() => {
  const rows = agendaGroups.value.flatMap((group) => group.rows);
  return (
    rows.find((t) => t.item.key === selectedKey.value)?.item.key ??
    rows.find((t) => !t.item.done)?.item.key ??
    rows[0]?.item.key
  );
});
const agendaList = ref<HTMLElement>();
function pickEvent(key: string) {
  const task = visible.value.find((t) => t.key === key);
  if (!task) return;
  selectedDay.value = new Date(task.start);
  selectedKey.value = key;
  collapsedTask.value = "";
  void nextTick(() => {
    const list = agendaList.value;
    const item = list?.querySelector<HTMLElement>(".picked");
    if (list && item) {
      const view = list.getBoundingClientRect();
      const row = item.getBoundingClientRect();
      if (row.top < view.top || row.bottom > view.bottom) {
        list.scrollTop += row.top - view.top - 4;
      }
    }
    if (window.innerWidth <= 1040)
      document.querySelector(".agenda")?.scrollIntoView({ block: "nearest" });
  });
}
function showDecision() {
  document.getElementById("draft-decision")?.scrollIntoView({ block: "start" });
}
async function showRecords() {
  taskListFilter.value = "all";
  goToTaskPage(1);
  expandedTasks.value = true;
  await nextTick();
  document
    .querySelector(".plan-task-details")
    ?.scrollIntoView({ block: "start" });
}
function colorClass(id: string) {
  return (
    "course-" +
    (Math.max(
      0,
      courses.value.findIndex((c) => c.id === id),
    ) %
      4)
  );
}
// Keep short evening schedules visible without hiding early or late tasks.
const exams = computed(() => examEvents(courses.value));
const timeBounds = computed(() => {
  const range = calendarRange.value;
  const tasks = [...calendarTasks.value, ...exams.value].filter(
    (t) =>
      !range ||
      (Date.parse(t.start) < range.end && Date.parse(t.end) > range.start),
  );
  if (!tasks.length) return { start: 8, end: 18 };
  const first = Math.min(
    ...tasks.map((t) =>
      range && Date.parse(t.start) < range.start
        ? 0
        : new Date(t.start).getHours(),
    ),
  );
  const last = Math.max(
    ...tasks.map((t) => {
      const end = new Date(t.end);
      return dateKey(end) !== dateKey(new Date(t.start))
        ? 24
        : end.getHours() + Number(end.getMinutes() > 0);
    }),
  );
  const start = Math.max(0, Math.min(first - 1, 18));
  return { start, end: Math.min(24, Math.max(start + 6, last + 1)) };
});
const calendar = computed<CalendarOptions>(() => ({
  plugins: [dayGrid, timeGrid, interaction],
  initialView: viewType.value,
  locale: zhCn,
  firstDay: 1,
  headerToolbar: false,
  allDaySlot: false,
  height: "auto",
  fixedWeekCount: false,
  slotMinTime: { hours: timeBounds.value.start },
  slotMaxTime: { hours: timeBounds.value.end },
  views: {
    timeGridWeek: {
      duration: { days: 7 },
      dateAlignment: "day",
      dateIncrement: { days: 7 },
    },
    dayGridMonth: { dayHeaderFormat: { weekday: "short" } },
  },
  slotLabelFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
  dayHeaderFormat: { weekday: "short", day: "numeric" },
  displayEventTime: false,
  eventMinHeight: 22,
  datesSet: updateCalendarRange,
  dateClick: ({ date }) => {
    selectedDay.value = date;
    selectedKey.value = "";
    collapsedTask.value = "";
  },
  eventDurationEditable: false,
  eventDrop: ({ event, revert }) => {
    const target = event.start && new Date(event.start);
    revert();
    if (target && !blocked.value) void quickMove(event.id, target);
  },
  events: [
    ...exams.value.map((e) => ({
      ...e,
      extendedProps: {
        ...e.extendedProps,
        hours: clock(e.start) + "–" + clock(e.end),
      },
    })),
    ...calendarTasks.value.map((item) => ({
      id: item.key,
      startEditable:
        !mockEnabled &&
        !showDraft.value &&
        !viewingHistory.value &&
        !item.done &&
        !blocked.value,
      title: item.title,
      start: item.start,
      end: item.end,
      classNames: [
        colorClass(item.courseId),
        item.done
          ? "task-done"
          : item.required
            ? "task-required"
            : "task-optional",
      ],
      extendedProps: {
        course: courses.value.find((c) => c.id === item.courseId)?.name ?? "",
        hours: clock(item.start) + "–" + clock(item.end),
        done: item.done,
      },
    })),
  ],
}));

function formatError(cause: unknown, fallback: string) {
  return formatUserError(cause, fallback);
}

async function refresh() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const [currentRes, drafts, versions] = await Promise.all([
      getCurrentPlan(),
      listPlanDrafts().catch(() => []),
      listPlanVersions().catch(() => []),
    ]);
    remote.value = currentRes.plan;
    remoteVersions.value = versions;
    const requested =
      typeof route.query.draft === "string" ? route.query.draft : undefined;
    const currentId = remote.value?.id ?? null;
    const candidate = chooseDraft(drafts, currentId, requested);
    const loaded = candidate
      ? await getPlanDraft(candidate.draftId)
      : undefined;
    const active = loaded
      ? chooseDraft([loaded], currentId, requested)
      : undefined;
    remoteDraft.value = active ?? null;
    showDraft.value = nextView(currentId, active, requested) === "draft";
    if (showDraft.value || requested) viewingHistory.value = null;
    if (requested && active?.draftId !== requested) clearDraftLink();
  } catch (cause) {
    error.value = formatError(cause, "无法读取正式计划。");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadCourses();
  void refresh();
  void checkTime();
  if (route.query.panel === "planning" && !mockEnabled) {
    void openPanel("planning");
    void router.replace({ query: { ...route.query, panel: undefined } });
  }
});
watch(
  () => route.query.draft,
  (id) => {
    if (id) void refresh();
  },
);

watch(pendingJobId, (jobId, _, onCleanup) => {
  let active = true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
  });
  pendingJobStatus.value = "";
  if (!jobId || mockEnabled) return;
  async function tick() {
    try {
      const job = await getJob(jobId);
      if (!active) return;
      pendingJobStatus.value = describeJob(job);
      if (job.status === "pending" || job.status === "running") {
        timer = setTimeout(tick, 2000);
        return;
      }
      if (job.status === "succeeded" && job.result?.type === "plan_draft") {
        const generated = await getPlanDraft(job.result.draftId);
        if (!active) return;
        if (
          remote.value &&
          (generated.stale || generated.basePlanVersionId !== remote.value.id)
        ) {
          pendingJobId.value = "";
          await refresh();
          notice.value = "当前计划已变化，已为你显示最新安排。";
          return;
        }
        remoteDraft.value = generated;
        switchView(true);
        notice.value = generated.canConfirm
          ? "草案已生成，核对安排后即可确认发布。"
          : "";
      } else if (job.status === "failed" || job.status === "cancelled") {
        failedJob.value = job.status === "failed" && job.canRetry ? job : null;
        notice.value = "";
        error.value = `计划生成${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
      }
      pendingJobId.value = "";
    } catch (cause) {
      if (!active) return;
      if (cause instanceof ApiError && !cause.retryable) {
        pendingJobId.value = "";
        notice.value = "";
        error.value = formatError(cause, "无法查询计划任务或读取草案。");
      } else {
        pendingJobStatus.value = "进度暂不可用，正在重新连接…";
        timer = setTimeout(tick, 5000);
      }
    }
  }
  void tick();
});

async function retryPlanJob() {
  const job = failedJob.value;
  if (!job?.canRetry || busy.value || pendingJobId.value) return;
  busy.value = true;
  try {
    const receipt = await retryJob(job.jobId, crypto.randomUUID());
    failedJob.value = null;
    error.value = "";
    notifyJobSubmitted();
    pendingJobId.value = receipt.jobId;
  } catch (cause) {
    if (cause instanceof ApiError && !cause.retryable) failedJob.value = null;
    error.value = formatError(cause, "重试未成功，请检查计划输入。");
  } finally {
    busy.value = false;
  }
}

async function startRemoteDraft(mode: "initial" | "replan") {
  if (
    mockEnabled ||
    busy.value ||
    loading.value ||
    pendingJobId.value ||
    timeBlocked.value ||
    !planConsentReady.value
  )
    return;
  const courseIds = [...planCourseIds.value];
  if (!courseIds.length) {
    error.value = "请选择至少一门课程后再生成计划草案。";
    return;
  }
  busy.value = true;
  error.value = "";
  consentRecovery.value = false;
  notice.value = "";
  try {
    if (!(await checkTime())) return;
    failedJob.value = null;
    if (mode === "initial") {
      const receipt = await requestInitialPlan(courseIds, crypto.randomUUID());
      notifyJobSubmitted();
      pendingJobId.value = receipt.jobId;
      notice.value = "已提交初次规划任务，正在后台生成…";
    } else if (mode === "replan" && remote.value) {
      const receipt = await requestReplan(
        courseIds,
        remote.value.id,
        crypto.randomUUID(),
      );
      notifyJobSubmitted();
      pendingJobId.value = receipt.jobId;
      notice.value = "已提交重规划任务，正在后台生成…";
    }
    dialog.value?.close();
  } catch (cause) {
    error.value = formatError(cause, "创建计划草案失败。");
    consentRecovery.value =
      cause instanceof ApiError
        ? /CONSENT/.test(cause.code)
        : error.value.includes("授权");
  } finally {
    busy.value = false;
  }
}

function grantAndGenerate() {
  planConsentReady.value = true;
  void startRemoteDraft(remote.value ? "replan" : "initial");
}
function planConsentGranted() {
  consentRecovery.value = false;
  planConsentReady.value = true;
  error.value = "";
  notice.value = "授权已生效，可生成计划草案。";
  void checkPlanConsent(planCourseIds.value);
}

const shanghaiDateFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
});

const shanghaiTimeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Shanghai",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
watch(
  () => remoteDraft.value?.draftId,
  () => {
    editTaskKey.value = "";
    editDay.value = "";
    editTime.value = "";
  },
);

function chooseTaskTime(key: string) {
  const task = editableTasks.value.find((item) => item.taskKey === key);
  if (!task) return;
  const start = new Date(task.startAt);
  editDay.value = shanghaiDateFormat.format(start);
  editTime.value = shanghaiTimeFormat.format(start);
}

async function adjustRemoteTask() {
  if (!remoteDraft.value || busy.value) return;
  const task = editableTasks.value.find(
    (item) => item.taskKey === editTaskKey.value,
  );
  if (!task || !editDay.value || !editTime.value || remoteDraft.value.stale)
    return;
  busy.value = true;
  error.value = "";
  try {
    const fixedStartAt = `${editDay.value}T${editTime.value.slice(0, 5)}:00+08:00`;
    remoteDraft.value = await patchPlanDraft(
      remoteDraft.value.draftId,
      remoteDraft.value.revision,
      [{ taskKey: task.taskKey, fixedStartAt }],
      crypto.randomUUID(),
    );
    notice.value = `草案任务「${task.title}」已重新校验排程。`;
  } catch (cause) {
    error.value = formatError(cause, "调整草案任务失败。");
  } finally {
    busy.value = false;
  }
}

async function handleConfirmRemoteDraft() {
  if (!remoteDraft.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const res = await confirmPlanDraft(
      remoteDraft.value.draftId,
      remoteDraft.value.revision,
      crypto.randomUUID(),
    );
    remote.value = res.plan;
    viewingHistory.value = null;
    remoteDraft.value = null;
    switchView(false);
    document.getElementById("plan-title")?.scrollIntoView({ block: "start" });
    notice.value = `已发布正式计划 V${res.plan.versionNumber}。`;
    await refresh();
  } catch (cause) {
    // CR-05：确认失败或 409 冲突时严禁覆盖当前正式计划
    error.value = formatError(
      cause,
      "草案确认失败，已保留原正式计划，请刷新后重试。",
    );
  } finally {
    busy.value = false;
  }
}

async function handleRejectRemoteDraft() {
  if (!remoteDraft.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await rejectPlanDraft(
      remoteDraft.value.draftId,
      remoteDraft.value.revision,
      crypto.randomUUID(),
    );
    remoteDraft.value = null;
    switchView(false);
    document.getElementById("plan-title")?.scrollIntoView({ block: "start" });
    notice.value = "已放弃草案，原正式计划保持有效。";
  } catch (cause) {
    error.value = formatError(cause, "放弃草案失败。");
  } finally {
    busy.value = false;
  }
}

const undoToastTaskKey = ref("");
const undoToastMessage = ref("");
const undoToastTask = computed(() =>
  remote.value?.tasks.find((t) => t.taskKey === undoToastTaskKey.value),
);

async function handleRemoteTaskProgress(
  task: Schema["StudyTask"],
  nextStatus: Schema["TaskStatus"],
) {
  if (!remote.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  if (nextStatus !== "completed") {
    undoToastTaskKey.value = "";
    undoToastMessage.value = "";
  }
  try {
    const res = await updateTaskProgress(
      remote.value.id,
      task,
      nextStatus,
      crypto.randomUUID(),
    );
    const reasons = formatPlanImpactReasons(res.planImpact.reasons);
    notice.value =
      task.status === "completed"
        ? "已撤销完成，恢复为" +
          taskStatusLabels[res.task.status] +
          "，剩余 " +
          res.task.remainingMinutes +
          " 分钟。"
        : res.planImpact.reviewSuggested
          ? `进度已更新；建议评估重规划${reasons.length ? `：${reasons.join("；")}` : "。"}`
          : `任务「${task.title}」进度已更新。`;
    await refresh();
    if (nextStatus === "completed") {
      undoToastTaskKey.value = task.taskKey;
      undoToastMessage.value = `已完成「${task.title}」`;
    }
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT")
      await refresh();
    error.value = formatError(cause, "更新任务进度失败。");
  } finally {
    busy.value = false;
  }
}

async function inspectVersion(versionId: string) {
  if (busy.value) return;
  if (versionId === remote.value?.id) {
    switchView(false);
    return;
  }
  busy.value = true;
  try {
    const result = await getPlanVersion(versionId);
    switchView(false);
    viewingHistory.value = result;
  } catch (cause) {
    error.value = formatError(cause, "无法加载历史版本，请重试。");
  } finally {
    busy.value = false;
  }
}

function createDraft() {
  draft.value = demoDraft();
  showDraft.value = true;
}
function confirm() {
  if (confirmDemoDraft(dailyMinutes.value)) showDraft.value = false;
}
function reject() {
  draft.value = null;
  showDraft.value = false;
}
function adjustFirst(event: Event) {
  const task = draft.value?.find((item) => item.required && !item.done);
  const time = (event.target as HTMLInputElement).value;
  if (!task || !time) return;
  adjustTaskStart(task, time);
}
const quickDialog = ref<HTMLDialogElement>();
const quickKey = ref("");
const quickTask = computed(() =>
  remote.value?.tasks.find((t) => t.taskKey === quickKey.value),
);
function inspectTask(key: string) {
  pickEvent(key);
  if (mockEnabled || showDraft.value || viewingHistory.value) return;
  quickKey.value = key;
  quickDialog.value?.showModal();
}
async function quickMove(key: string, when?: Date) {
  quickDialog.value?.close();
  pickEvent(key);
  await openPanel("manual");
  moveKey.value = key;
  resetMove();
  if (when) {
    moveDay.value = shanghaiDateFormat.format(when);
    moveTime.value = shanghaiTimeFormat.format(when);
  }
}
const subset = ref<"all" | "overdue" | "today" | "insert">("all");
const insertCourseIds = ref<string[]>([]);
const pointMinutes = ref(20);
const overdueTaskCount = computed(
  () =>
    remote.value?.tasks.filter((t) => t.status !== "completed" && t.overdue)
      .length ?? 0,
);
const todayPendingTaskCount = computed(() => {
  const today = shanghaiDateFormat.format(new Date());
  return (
    remote.value?.tasks.filter(
      (t) =>
        t.status !== "completed" &&
        shanghaiDateFormat.format(new Date(t.startAt)) === today,
    ).length ?? 0
  );
});
const subsetOptions = computed(() => [
  { value: "all", label: "重新规划全部未完成任务" },
  {
    value: "overdue",
    label: `仅重排逾期任务（${overdueTaskCount.value} 项）`,
  },
  {
    value: "today",
    label: `仅重排今日剩余任务（${todayPendingTaskCount.value} 项）`,
  },
  { value: "insert", label: "保留原安排，插入新课程" },
]);
const partialScopeEmpty = computed(
  () =>
    (subset.value === "overdue" && overdueTaskCount.value === 0) ||
    (subset.value === "today" && todayPendingTaskCount.value === 0),
);
async function partialPreview() {
  const plan = remote.value,
    scope = subset.value;
  if (!plan || blocked.value || scope === "all" || partialScopeEmpty.value)
    return;
  busy.value = true;
  error.value = "";
  try {
    const ids =
      scope === "insert"
        ? Array.from(new Set([...plan.courseIds, ...insertCourseIds.value]))
        : plan.courseIds;
    if (
      ids.length > 10 ||
      (scope === "insert" && ids.length === plan.courseIds.length)
    )
      throw new Error("请选择原计划之外的课程，合计不超过 10 门。");
    const draft = await createManualAdjustmentDraft(
      ids,
      plan.id,
      crypto.randomUUID(),
      {
        adjustmentScope: scope,
        ...(scope === "insert" ? { minutesPerPoint: pointMinutes.value } : {}),
      },
    );
    remoteDraft.value = draft;
    switchView(true);
    notice.value = "已生成调整草案，请核对变更后确认发布。";
    await nextTick();
    showDecision();
  } catch (e) {
    error.value = formatError(e, "无法生成局部调整草案。");
  } finally {
    busy.value = false;
  }
}
const changeSummary = computed(() => {
  const draftVal = remoteDraft.value;
  if (!draftVal) return [];
  const rows = draftVal.diff ?? [];
  const changedKeys = new Set(
    rows.filter((r) => r.change !== "unchanged").map((r) => r.taskKey),
  );
  const unchangedCount = rows.filter((r) => r.change === "unchanged").length;
  const retained =
    unchangedCount ||
    draftVal.tasks.filter(
      (t) => t.status !== "completed" && !changedKeys.has(t.taskKey),
    ).length;
  const rescheduled = rows.filter((r) => r.change === "rescheduled").length;
  const added = rows.filter((r) => r.change === "added").length;
  const updated = rows.filter((r) => r.change === "updated").length;
  const removed = rows.filter((r) => r.change === "removed").length;
  const unscheduled = rows.filter((r) => r.change === "unscheduled").length;
  const completed =
    remote.value?.tasks.filter((t) => t.status === "completed").length ?? 0;
  const items = [
    { label: "保留原安排", count: retained },
    { label: "调整学习时间", count: rescheduled },
    { label: "新增任务", count: added },
    { label: "已完成任务", count: completed },
  ];
  if (updated) items.push({ label: "更新任务", count: updated });
  if (removed) items.push({ label: "移除任务", count: removed });
  if (unscheduled) items.push({ label: "未排入", count: unscheduled });
  return items;
});
const changedDiffRows = computed(() =>
  (remoteDraft.value?.diff ?? []).filter((r) => r.change !== "unchanged"),
);
const executionStateLabels = {
  needs_adjustment: "需调整",
  unavailable: "不可用",
};
const taskStatusLabels: Record<Schema["TaskStatus"], string> = {
  not_started: "未开始",
  in_progress: "进行中",
  completed: "已完成",
};

const draftModeLabels: Record<Schema["PlanMode"], string> = {
  initial: "初次规划",
  replan: "重规划",
  manual_adjustment: "手动改期",
};
const feasibilityLabels: Record<Schema["Feasibility"], string> = {
  feasible: "可行",
  not_found: "未找到可行解",
  proven_insufficient: "可用时间不足",
};
const diffChangeLabels: Record<string, string> = {
  added: "新增",
  removed: "移除",
  rescheduled: "调整时间",
  updated: "更新",
  unscheduled: "未排入",
  unchanged: "保持不变",
};
function draftTaskTitle(taskKey: string) {
  return (
    remoteDraft.value?.tasks.find((item) => item.taskKey === taskKey)?.title ??
    remoteDraft.value?.unscheduledTasks.find((item) => item.taskKey === taskKey)
      ?.title ??
    remote.value?.tasks.find((item) => item.taskKey === taskKey)?.title ??
    taskKey
  );
}
const needsUpdate = computed(
  () => showDraft.value && !!remoteDraft.value?.stale,
);
watch(notice, (message, _, cleanup) => {
  if (!message) return;
  const timer = setTimeout(() => {
    notice.value = "";
  }, 5000);
  cleanup(() => clearTimeout(timer));
});
const planStatus = computed(() => {
  if (loading.value) return "加载中";
  if (pendingJobId.value) return "正在生成";
  if (needsUpdate.value) return "需要更新";
  if (showDraft.value) return "草案待确认";
  if (viewingHistory.value)
    return "历史 V" + viewingHistory.value.versionNumber;
  if (remote.value) return "生效中 V" + remote.value.versionNumber;
  if (mockEnabled && version.value) return "生效中 V" + version.value;
  return hasDraft.value ? "草案待确认" : "尚未生成";
});
const draftSummary = computed(() => {
  const current = remoteDraft.value;
  if (!current || !showDraft.value) return "";
  if (current.canConfirm) return "计划草案等待确认";
  const missed = current.unscheduledTasks.filter(
    (task) => task.required,
  ).length;
  const gap = current.gapMinutes;
  if (!missed) return "草案存在排程冲突，暂不可发布。";
  return (
    "有 " +
    missed +
    " 项必做任务未排入" +
    (gap && gap > 0 ? "，考前至少还需 " + gap + " 分钟" : "") +
    "。"
  );
});
</script>

<template>
  <section aria-labelledby="plan-title">
    <header class="ep-page-head planner-head">
      <div class="ep-row">
        <h1 id="plan-title">复习计划</h1>
        <span
          class="ep-badge"
          :data-state="
            remote && !showDraft && !viewingHistory ? 'ready' : undefined
          "
          >{{ planStatus }}</span
        >
      </div>
      <div class="ep-actions">
        <button
          v-if="remote"
          :disabled="blocked"
          aria-haspopup="dialog"
          @click="openPanel('history')"
        >
          <Clock class="ep-icon" />历史版本
        </button>
        <button
          v-if="remote && !viewingHistory"
          :disabled="blocked"
          aria-haspopup="dialog"
          @click="openPanel('manual')"
        >
          <Calendar class="ep-icon" />手动改期
        </button>
        <button
          v-if="!needsUpdate && !viewingHistory"
          class="primary"
          :disabled="blocked"
          @click="mockEnabled ? createDraft() : openPanel('planning')"
        >
          <Refresh class="ep-icon" />{{
            remote || mockEnabled
              ? "重新规划"
              : hasDraft
                ? "重新生成"
                : "生成计划"
          }}
        </button>
      </div>
    </header>
    <dialog
      ref="quickDialog"
      class="ep-dialog task-popover"
      aria-label="任务详情"
      @click.self="quickDialog?.close()"
    >
      <div v-if="quickTask" class="ep-fields">
        <header class="ep-card-head">
          <h3>{{ quickTask.title }}</h3>
          <button @click="quickDialog?.close()">关闭</button>
        </header>
        <p>
          {{ shanghaiDateFormat.format(new Date(quickTask.startAt)) }} ·
          {{ clock(quickTask.startAt) }} – {{ clock(quickTask.endAt) }} ·
          {{ taskStatusLabels[quickTask.status] }}
        </p>
        <p v-if="quickTask.executionState !== 'valid'" class="task-issue">
          <span class="ep-badge" :data-tone="taskBadgeTone(quickTask)">{{
            taskLabel(quickTask)
          }}</span>
          {{ formatTaskReasons(quickTask.executionReasons) }}
        </p>
        <div class="ep-actions">
          <RouterLink
            v-if="taskReading(quickTask)"
            :to="taskReading(quickTask)!"
            class="ep-button primary"
            >打开复习资料</RouterLink
          >
          <template v-if="quickTask.status !== 'completed'">
            <button
              v-if="canStudy(quickTask)"
              :disabled="busy"
              @click="
                quickDialog?.close();
                handleRemoteTaskProgress(quickTask, 'completed');
              "
            >
              {{ quickTask.overdue ? "补记完成" : "标为完成" }}
            </button>
            <button
              :disabled="blocked"
              @click="
                quickMove(
                  quickTask.taskKey,
                  new Date(
                    Math.ceil(
                      Math.max(Date.now(), Date.parse(quickTask.startAt)) /
                        60000,
                    ) *
                      60000 +
                      1800000,
                  ),
                )
              "
            >
              推迟 30 分钟
            </button>
            <button
              :disabled="blocked"
              @click="
                quickMove(
                  quickTask.taskKey,
                  new Date(
                    shanghaiDateFormat.format(new Date(Date.now() + 86400000)) +
                      'T' +
                      shanghaiTimeFormat
                        .format(new Date(quickTask.startAt))
                        .slice(0, 5) +
                      ':00+08:00',
                  ),
                )
              "
            >
              移至明天
            </button>
            <button :disabled="blocked" @click="quickMove(quickTask.taskKey)">
              调整时间
            </button>
          </template>
          <button
            v-else-if="quickTask.undoCompletion"
            :disabled="busy"
            @click="
              quickDialog?.close();
              handleRemoteTaskProgress(
                quickTask,
                quickTask.undoCompletion.status,
              );
            "
          >
            撤销完成
          </button>
        </div>
      </div>
    </dialog>
    <div v-if="viewingHistory" class="ep-banner ep-card-head">
      <strong
        >正在查看历史版本 V{{
          viewingHistory.versionNumber
        }}，仅供查阅。</strong
      ><button @click="switchView(false)">返回当前计划</button>
    </div>
    <nav class="plan-tabs" aria-label="计划视图">
      <button
        :aria-pressed="!showDraft && !viewingHistory"
        :disabled="busy"
        @click="switchView(false)"
      >
        当前计划
      </button>
      <button
        v-if="hasDraft && !remoteDraft?.stale"
        :disabled="busy"
        :aria-pressed="showDraft"
        @click="switchView(true)"
      >
        待确认草案 <span>1</span>
      </button>
      <button
        v-if="!mockEnabled"
        aria-haspopup="dialog"
        :disabled="blocked"
        @click="openPanel('settings')"
      >
        <Setting class="ep-icon" />计划设置
      </button>
    </nav>
    <section
      v-if="needsUpdate"
      class="ep-banner ep-card-glow plan-pending update-notice"
      aria-labelledby="update-heading"
    >
      <Clock class="ep-icon" aria-hidden="true" />
      <div>
        <h2 id="update-heading">复习计划需要更新</h2>
        <p>你的学习信息已发生变化，请重新生成计划，以获得最新的复习安排。</p>
      </div>
      <button
        type="button"
        class="primary"
        :disabled="busy || loading || !!pendingJobId"
        aria-haspopup="dialog"
        @click="openPanel('planning')"
      >
        <Refresh class="ep-icon" aria-hidden="true" />重新生成计划
      </button>
    </section>

    <dialog
      v-if="!mockEnabled"
      ref="dialog"
      class="ep-dialog plan-panel"
      :class="{ drawer: panel === 'history' }"
      aria-labelledby="panel-title"
      @cancel.prevent="dismiss"
    >
      <header class="ep-card-head">
        <h2 id="panel-title">{{ panelTitle }}</h2>
        <button
          class="panel-close"
          aria-label="关闭"
          :disabled="busy"
          @click="dismiss"
        >
          ×
        </button>
      </header>
      <template v-if="panel === 'history'">
        <button
          v-if="remote"
          :disabled="busy"
          class="version-entry active-version"
          @click="switchView(false)"
        >
          <div>
            <strong>● V{{ remote.versionNumber }} 当前生效</strong
            ><small>{{
              shanghaiDateFormat.format(new Date(remote.confirmedAt))
            }}</small>
          </div>
        </button>
        <div v-for="row in historyRows" :key="row.id" class="version-entry">
          <div>
            <strong>V{{ row.versionNumber }} 历史版本</strong
            ><small>{{
              shanghaiDateFormat.format(new Date(row.confirmedAt))
            }}</small>
          </div>
          <button :disabled="busy" @click="inspectVersion(row.id)">
            查看安排 ›
          </button>
        </div>
        <p v-if="!historyRows.length" class="ep-muted">还没有更早的版本。</p>
        <button :disabled="busy" @click="switchView(false)">
          {{ busy ? "正在加载…" : "返回当前计划" }}
        </button>
      </template>
      <form
        v-else-if="panel === 'manual'"
        class="plan-generation"
        @submit.prevent="previewMove"
      >
        <template v-if="moveTasks.length">
          <div class="move-task-field">
            <span class="move-task-label">复习任务</span>
            <AppSelect
              :model-value="moveKey"
              :options="moveTaskOptions"
              :disabled="busy"
              :teleported="false"
              aria-label="复习任务"
              @change="handleMoveTaskChange(String($event))"
            />
          </div>
          <small v-if="moveTask" class="ep-muted"
            >原安排 {{ shanghaiDateFormat.format(new Date(moveTask.startAt)) }}
            {{ shanghaiTimeFormat.format(new Date(moveTask.startAt)) }} –
            {{ shanghaiTimeFormat.format(new Date(moveTask.endAt)) }}</small
          >
          <div class="move-fields">
            <label
              >日期<input
                type="date"
                v-model="moveDay"
                :min="shanghaiDateFormat.format(new Date())"
                required
                :disabled="busy"
            /></label>
            <label
              >开始时间<input
                type="time"
                v-model="moveTime"
                required
                :disabled="busy"
            /></label>
          </div>
          <p class="panel-hint">
            {{
              unchanged
                ? "请选择新的日期或开始时间。"
                : "预览会创建改期草案，确认发布后才会更新当前计划。"
            }}
          </p>
        </template>
        <p v-else>当前计划没有可以改期的任务。</p>
        <footer>
          <button type="button" :disabled="busy" @click="dismiss">取消</button
          ><button
            v-if="moveTasks.length"
            class="primary"
            :disabled="blocked || unchanged || !moveTime || !moveDay"
          >
            {{ busy ? "正在校验…" : "预览改期" }}
          </button>
        </footer>
      </form>
      <section v-else class="plan-generation">
        <label v-if="remote && panel === 'planning'"
          >调整范围
          <AppSelect
            v-model="subset"
            aria-label="调整范围"
            :options="subsetOptions"
            :disabled="busy"
          />
        </label>
        <div v-if="subset !== 'all'" class="ep-fields">
          <p v-if="partialScopeEmpty" class="ep-muted">
            {{
              subset === "overdue"
                ? "当前没有可重排的逾期任务。"
                : "今天没有待完成的剩余任务。"
            }}
          </p>
          <p v-else class="ep-muted">
            保留范围外的原任务时间，仅在可用时段内安排变动项，预览确认后生效。
          </p>
          <template v-if="subset === 'insert'">
            <label
              v-for="course in courses.filter(
                (c) => !remote?.courseIds.includes(c.id),
              )"
              :key="course.id"
              ><input
                type="checkbox"
                v-model="insertCourseIds"
                :value="course.id"
              />{{ course.name }}</label
            >
            <p v-if="courses.every((c) => remote?.courseIds.includes(c.id))">
              当前没有新课程可插入。
            </p>
            <label
              >每个可复习知识点安排一项必做任务，时长（分钟）<input
                type="number"
                min="5"
                max="120"
                v-model.number="pointMinutes"
            /></label>
          </template>
          <button
            class="primary"
            :disabled="
              blocked ||
              partialScopeEmpty ||
              (subset === 'insert' &&
                (!insertCourseIds.length ||
                  !Number.isInteger(pointMinutes) ||
                  pointMinutes < 5 ||
                  pointMinutes > 120))
            "
            @click="partialPreview"
          >
            预览调整
          </button>
        </div>
        <template v-else>
          <fieldset
            class="plan-course-scope"
            :disabled="busy || loading || !!pendingJobId"
          >
            <legend>选择课程 · 已选 {{ selectedPlanCourses.length }} 门</legend>
            <label v-for="course in courses" :key="course.id">
              <input
                v-model="planCourseIds"
                type="checkbox"
                :value="course.id"
              />
              {{ course.name }}
              <small>{{
                course.examAt
                  ? new Date(course.examAt).toLocaleString("zh-CN", {
                      timeZone: "Asia/Shanghai",
                      month: "numeric",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })
                  : "未设考试时间"
              }}</small>
            </label>
            <RouterLink v-if="!courses.length" to="/courses"
              >前往我的课程</RouterLink
            >
            <small v-else-if="!planCourseIds.length"
              >请至少选择一门课程。</small
            >
            <span v-else-if="consentCheckFailed" role="alert" class="ep-row">
              授权状态读取失败。
              <button
                type="button"
                class="ep-btn-sm"
                @click="checkPlanConsent(planCourseIds)"
              >
                重试读取
              </button>
            </span>
            <small v-else-if="planConsentReady === null" role="status"
              >正在检查授权…</small
            >
            <div v-else class="ep-row">
              <span
                class="ep-badge"
                :data-state="planConsentReady ? 'ready' : undefined"
                :class="{ 'plan-consent-required': !planConsentReady }"
              >
                {{ planConsentReady ? "已授权" : "所选课程尚未授权" }}
              </span>
              <button
                v-if="alternativePlanConsent"
                type="button"
                class="ep-btn-sm tone-teal"
                @click="applyPlanConsentScope(alternativePlanConsent.courseIds)"
              >
                改用已授权课程（{{
                  formatPlanCourseNames(alternativePlanConsent.courseIds)
                }}）
              </button>
              <ConsentAction
                v-if="!planConsentReady && panel === 'planning'"
                :action="
                  !timeBlocked && !blocked && availability
                    ? '生成计划草案'
                    : undefined
                "
                :request-key="
                  JSON.stringify([
                    planCourseIds,
                    remote?.id,
                    availability?.revision,
                  ])
                "
                @proceed="grantAndGenerate"
                class="ep-btn-sm tone-amber"
                purpose="plan_generation"
                :courses="selectedPlanCourses"
                @granted="planConsentGranted"
              >
                授权所选课程
              </ConsentAction>
            </div>
          </fieldset>

          <div v-if="checkingTime && !availability" role="status">
            正在检查考前学习时段…
          </div>
          <div
            v-else-if="timeError || timeIssue"
            class="ep-banner ep-card-head"
            role="status"
          >
            <span>{{ timeError || timeIssue?.message }}</span>
            <div class="ep-actions">
              <RouterLink
                v-if="timeIssue"
                class="ep-button ep-btn-sm"
                :to="
                  timeIssue.target === '/courses'
                    ? '/courses'
                    : availabilityLink
                "
              >
                {{
                  timeIssue.target === "/courses"
                    ? "设置考试时间"
                    : "设置学习时段"
                }}
              </RouterLink>
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="checkingTime || busy"
                @click="checkTime"
              >
                重新检查
              </button>
            </div>
          </div>

          <div class="time-summary" v-if="availability && !timeIssue">
            <strong>可用学习时间</strong
            ><small>每天最多 {{ availability.dailyLimitMinutes }} 分钟</small>
            <div v-for="(slot, index) in availability.weeklySlots" :key="index">
              周{{ "一二三四五六日"[slot.weekday - 1] }} {{ slot.start }} –
              {{ slot.end }}
            </div>
            <small v-if="availability.dateOverrides.length"
              >另有
              {{ availability.dateOverrides.length }}
              天单独设置了学习时间</small
            >
          </div>

          <div
            v-if="panel === 'settings' || timeIssue?.target !== '/availability'"
            class="plan-version-links"
          >
            <RouterLink
              v-if="timeIssue?.target !== '/availability'"
              class="ep-button tone-teal plan-shortcut-btn"
              :to="availabilityLink"
              ><Timer
                class="ep-icon"
                aria-hidden="true"
              />配置可用时间</RouterLink
            >
            <ConsentAction
              v-if="panel === 'settings' && selectedPlanCourses.length"
              class="tone-amber plan-shortcut-btn"
              purpose="plan_generation"
              :courses="selectedPlanCourses"
              @granted="planConsentGranted"
              ><Lock
                class="ep-icon"
                aria-hidden="true"
              />模型授权</ConsentAction
            >
          </div>

          <p v-if="panel === 'planning'" class="panel-hint">
            {{
              remote
                ? "生成草案后，当前计划仍然有效。"
                : "生成草案后，请核对安排并确认发布。"
            }}
          </p>
          <p v-else class="ep-muted">
            课程选择仅用于本次规划。学习时间和授权分别保存。
          </p>
          <footer>
            <button :disabled="busy" @click="dismiss">取消</button>
            <button
              v-if="panel === 'settings'"
              class="primary"
              :disabled="!planCourseIds.length || blocked"
              @click="saveSettings"
            >
              应用设置
            </button>
            <button
              v-else
              class="primary"
              :disabled="
                blocked ||
                timeBlocked ||
                !planCourseIds.length ||
                !planConsentReady
              "
              @click="startRemoteDraft(remote ? 'replan' : 'initial')"
            >
              {{ busy ? "正在提交…" : "生成草案" }}
            </button>
          </footer>
        </template>
      </section>
      <p v-if="error" role="alert" class="ep-error">{{ error }}</p>
    </dialog>

    <p v-if="loading" role="status">正在查看当前计划…</p>
    <p v-if="pendingJobId" id="plan-job" role="status">
      计划生成状态 · {{ pendingJobStatus || "正在获取进度…" }}
    </p>
    <p v-if="notice && !pendingJobId" class="panel-hint" role="status">
      {{ notice }}
    </p>
    <p v-if="error && !dialog?.open" class="ep-error" role="alert">
      {{ error }}
      <button
        v-if="failedJob?.canRetry"
        type="button"
        :disabled="busy"
        @click="retryPlanJob"
      >
        重试排程
      </button>
      <button v-else type="button" @click="refresh">刷新计划</button>
    </p>
    <div
      v-if="consentRecovery && !dialog?.open"
      class="ep-banner plan-consent-recovery"
    >
      <div>
        <strong>当前授权不覆盖所选课程范围。</strong>
        <p>请核对所选课程并补充计划生成授权。</p>
      </div>
      <ConsentAction
        class="tone-amber"
        purpose="plan_generation"
        :courses="selectedPlanCourses"
        @granted="planConsentGranted"
      >
        授权所选课程
      </ConsentAction>
    </div>

    <div
      v-if="hasDraft && showDraft && !needsUpdate"
      class="ep-banner ep-card-head ep-card-glow plan-pending"
    >
      <div class="ep-row">
        <Warning class="ep-icon" aria-hidden="true" />
        <strong>{{ draftSummary || "有尚未处理的计划草案" }}</strong>
        <RouterLink
          v-if="
            showDraft &&
            remoteDraft &&
            !remoteDraft.stale &&
            remoteDraft.feasibility === 'proven_insufficient'
          "
          class="ep-button ep-btn-sm"
          :to="availabilityLink"
          >调整学习时段</RouterLink
        >
      </div>
      <button type="button" @click="showDecision" class="ep-btn-sm">
        查看草案详情 →
      </button>
    </div>
    <div class="plan-layout">
      <article class="ep-card plan-calendar">
        <header class="calendar-tools">
          <button @click="calendarRef?.getApi().today()">今天</button>
          <button aria-label="上一期" @click="calendarRef?.getApi().prev()">
            <ArrowLeft class="ep-icon" />
          </button>
          <button aria-label="下一期" @click="calendarRef?.getApi().next()">
            <ArrowRight class="ep-icon" />
          </button>
          <h2>{{ calendarTitle }}</h2>
          <div class="views">
            <button
              v-for="(label, key) in views"
              :key="key"
              :aria-pressed="viewType === key"
              @click="calendarRef?.getApi().changeView(key, selectedDay)"
            >
              {{ label }}
            </button>
          </div>
        </header>
        <div class="legend">
          <span
            v-if="exams.length"
            class="exam-legend"
            title="考试按课程考试时间起算，固定展示一小时，不计入复习时长"
            >★ 考试</span
          >
          <span
            v-for="course in legend"
            :key="course.id"
            :class="colorClass(course.id)"
            ><i />{{ course.name }}</span
          >
          <button
            role="switch"
            :aria-checked="showCompletedHistory"
            @click="showCompletedHistory = !showCompletedHistory"
          >
            <em />显示已完成历史
          </button>
        </div>
        <div class="plan-calendar-shell">
          <FullCalendar ref="calendarRef" :options="calendar">
            <template #eventContent="{ event }">
              <div
                v-if="event.extendedProps.exam"
                class="calendar-task-content exam-label"
                :title="event.title + ' · ' + event.extendedProps.hours"
                :aria-label="event.title + ' · ' + event.extendedProps.hours"
              >
                <strong>★ {{ event.title }}</strong>
              </div>
              <button
                v-else
                class="calendar-task-content"
                type="button"
                @click="inspectTask(event.id)"
                :title="
                  event.title +
                  ' · ' +
                  event.extendedProps.hours +
                  ' · ' +
                  event.extendedProps.course
                "
              >
                <strong>{{ event.title }}</strong>
              </button>
            </template>
          </FullCalendar>
        </div>
        <p v-if="!visible.length && !loading" class="ep-empty">
          {{
            !needsUpdate && showDraft && remoteDraft?.unscheduledTasks.length
              ? "草案中没有任务排入日历，请查看未排入原因。"
              : "暂无复习任务"
          }}
        </p>
        <p
          v-else-if="visible.length && !calendarTasks.length"
          class="ep-empty"
          role="status"
        >
          当前计划暂无待执行任务，已完成记录见任务详情。
        </p>
        <details
          v-if="visible.length"
          class="plan-task-details"
          :open="expandedTasks"
          @toggle="expandedTasks = ($event.target as HTMLDetailsElement).open"
        >
          <summary>任务详情与完成记录 · {{ visible.length }} 项</summary>
          <p
            v-if="
              !showDraft &&
              !viewingHistory &&
              remote?.tasks.some((t) => t.executionState === 'needs_adjustment')
            "
            class="ep-muted"
          >
            逾期或时段冲突的任务仍可复习、补记完成。前置任务或资料有问题时请先处理。
          </p>
          <div
            v-if="!mockEnabled && !showDraft && !viewingHistory && remote"
            class="ep-tabs plan-task-filter"
            role="group"
            aria-label="筛选任务状态"
          >
            <button
              type="button"
              :aria-pressed="taskListFilter === 'all'"
              @click="taskListFilter = 'all'"
            >
              全部 {{ remote.tasks.length }}
            </button>
            <button
              type="button"
              :aria-pressed="taskListFilter === 'pending'"
              @click="taskListFilter = 'pending'"
            >
              待完成
              {{ remote.tasks.filter((t) => t.status !== "completed").length }}
            </button>
            <button
              type="button"
              :aria-pressed="taskListFilter === 'completed'"
              @click="taskListFilter = 'completed'"
            >
              已完成
              {{ remote.tasks.filter((t) => t.status === "completed").length }}
            </button>
          </div>
          <nav
            v-if="recordPage.pages > 1"
            class="ep-actions task-pagination"
            aria-label="任务记录分页"
          >
            <button
              type="button"
              class="ep-btn-sm"
              :disabled="recordPage.page === 1"
              @click="goToTaskPage(recordPage.page - 1)"
            >
              上一页
            </button>
            <span class="ep-muted" aria-live="polite">
              第 {{ recordPage.page }} / {{ recordPage.pages }} 页 ·
              {{ recordPage.total }} 项
            </span>
            <button
              type="button"
              class="ep-btn-sm"
              :disabled="recordPage.page === recordPage.pages"
              @click="goToTaskPage(recordPage.page + 1)"
            >
              下一页
            </button>
            <form
              class="task-jump"
              @submit.prevent="goToTaskPage(Number(taskJump))"
            >
              <label for="task-jump-page">跳至</label>
              <input
                id="task-jump-page"
                v-model="taskJump"
                type="number"
                inputmode="numeric"
                class="ep-control"
                min="1"
                :max="recordPage.pages"
                step="1"
                required
                aria-label="任务跳转页码"
              />
              <button type="submit" class="ep-btn-sm">跳转</button>
            </form>
          </nav>
          <p v-if="!recordPage.total" class="ep-empty">
            当前筛选条件下暂无任务
          </p>
          <ul
            v-else-if="recordPage.current"
            :key="taskListFilter + recordPage.page"
            class="ep-list ep-scroll-list"
            aria-label="任务详情与完成记录"
          >
            <li
              v-for="task in recordPage.items"
              :key="task.taskKey"
              :id="'plan-task-' + task.taskKey"
              tabindex="-1"
              class="ep-actions ep-row-card task-record"
              :data-completed="task.status === 'completed'"
              :class="{ 'task-located': focusedKey === task.taskKey }"
            >
              <span>
                {{ task.title }} · {{ task.required ? "必做" : "可选" }} ·
                {{ taskStatusLabels[task.status] ?? task.status }}（剩余
                {{ task.remainingMinutes }} 分钟）
              </span>
              <span v-if="task.executionState !== 'valid'" class="task-issue">
                <span class="ep-badge" :data-tone="taskBadgeTone(task)">{{
                  taskLabel(task)
                }}</span>
                {{ formatTaskReasons(task.executionReasons) }}
              </span>
              <button
                v-if="task.status === 'completed' && task.undoCompletion"
                class="ep-btn-sm"
                type="button"
                :disabled="busy"
                @click="
                  handleRemoteTaskProgress(task, task.undoCompletion.status)
                "
              >
                撤销完成
              </button>
              <small v-else-if="task.status === 'completed'" class="ep-muted"
                >历史完成记录 · 只读</small
              >
              <RouterLink
                v-if="taskReading(task)"
                class="ep-button ep-btn-sm"
                :to="taskReading(task)!"
                >打开复习资料</RouterLink
              >
              <template v-if="canStudy(task) && task.status !== 'completed'">
                <button
                  v-if="task.status === 'not_started'"
                  type="button"
                  class="ep-btn-sm tone-indigo"
                  :disabled="busy"
                  @click="handleRemoteTaskProgress(task, 'in_progress')"
                >
                  标为进行中
                </button>
                <button
                  type="button"
                  class="ep-btn-sm tone-teal"
                  :disabled="busy"
                  @click="handleRemoteTaskProgress(task, 'completed')"
                >
                  标为已完成
                </button>
              </template>
            </li>
          </ul>
          <ul
            v-else
            :key="recordPage.page"
            class="ep-list ep-scroll-list"
            aria-label="计划任务详情"
          >
            <li
              v-for="item in recordPage.items"
              :key="item.key"
              :id="'plan-task-' + item.key"
              tabindex="-1"
              class="ep-row-card task-record"
              :data-completed="item.done"
              :class="{ 'task-located': focusedKey === item.key }"
            >
              <span
                >{{ item.title }} · {{ item.required ? "必做" : "可选" }}</span
              >
              <label
                v-if="mockEnabled && (!showDraft || !draft) && item.required"
                ><input v-model="item.done" type="checkbox" /> 标为完成</label
              >
              <span v-else-if="item.done"> · 已完成</span>
              <span
                v-if="item.executionState && item.executionState !== 'valid'"
                class="ep-badge"
              >
                {{ executionStateLabels[item.executionState] }}
              </span>
            </li>
          </ul>
        </details>
      </article>
      <div class="plan-sidebar">
        <article class="ep-card plan-week">
          <h2>{{ showDraft ? "草案概览" : periodName + "进度" }}</h2>
          <div v-if="!showDraft" class="progress-row">
            <div
              class="plan-ring"
              :style="{ '--completion': (weekSummary.percent ?? 0) + '%' }"
              role="img"
              :aria-label="
                '必做完成率 ' +
                (weekSummary.percent === null
                  ? '暂无'
                  : weekSummary.percent + '%')
              "
            >
              <div>
                <strong>{{
                  weekSummary.percent === null ? "—" : weekSummary.percent + "%"
                }}</strong>
              </div>
            </div>
            <div>
              <small>必做已完成</small
              ><b>{{ weekSummary.finished }} / {{ weekSummary.required }}</b>
            </div>
          </div>
          <div class="metrics">
            <div>
              <small>排定任务</small><b>{{ weekSummary.count }} 项</b>
            </div>
            <div>
              <small>计划时长</small><b>{{ weekSummary.minutes }} 分钟</b>
            </div>
          </div>
        </article>
        <article class="ep-card agenda">
          <header>
            <h2>{{ isToday ? "今日" : "当日" }}任务</h2>
            <small>{{ dayLabel }}</small>
          </header>
          <p v-if="!agendaGroups.length" class="ep-muted">
            {{
              loading
                ? "正在加载…"
                : !showCompletedHistory && dailyHistory.length
                  ? `当天暂无待执行任务，有 ${dailyHistory.length} 项已完成历史记录。`
                  : "当天暂无可显示的任务"
            }}
            <button
              v-if="!loading && !showCompletedHistory && dailyHistory.length"
              type="button"
              class="ep-btn-sm"
              @click="showCompletedHistory = true"
            >
              显示已完成历史
            </button>
          </p>
          <div
            v-else
            ref="agendaList"
            :key="dateKey(selectedDay)"
            class="ep-scroll-list agenda-list"
          >
            <template v-for="group in agendaGroups" :key="group.key">
              <p v-if="group.history" class="agenda-history-title">
                <strong>已完成历史记录</strong>
                <small>保留原完成时间，不参与当前排程</small>
              </p>
              <div
                v-for="{ item, source } in group.rows"
                :key="item.key"
                class="agenda-item"
                :data-completed="item.done ? 'true' : undefined"
                :class="[
                  colorClass(item.courseId),
                  { picked: item.key === chosenKey },
                ]"
              >
                <button
                  class="agenda-pick"
                  :aria-expanded="
                    item.key === chosenKey && collapsedTask !== item.key
                  "
                  @click="
                    collapsedTask =
                      item.key === chosenKey && collapsedTask !== item.key
                        ? item.key
                        : '';
                    selectedKey = item.key;
                  "
                >
                  <i /><strong>{{ item.title }}</strong
                  ><small
                    >{{ clock(item.start) }} – {{ clock(item.end) }} ·
                    {{ item.required ? "必做" : "可选" }}</small
                  >
                  <span>{{
                    item.done
                      ? "已完成"
                      : showDraft
                        ? "草案"
                        : source
                          ? taskStatusLabels[source.status]
                          : "待复习"
                  }}</span>
                </button>
                <div
                  v-if="item.key === chosenKey && collapsedTask !== item.key"
                  class="ep-actions"
                >
                  <RouterLink
                    v-if="source && taskReading(source)"
                    class="ep-button primary ep-btn-sm"
                    :to="taskReading(source)!"
                    >打开复习资料</RouterLink
                  >
                  <button
                    v-if="source && canStudy(source) && !item.done"
                    class="ep-btn-sm"
                    :disabled="busy"
                    @click="handleRemoteTaskProgress(source, 'completed')"
                  >
                    标为已完成
                  </button>
                  <button
                    v-else-if="source?.undoCompletion"
                    :disabled="busy"
                    @click="
                      handleRemoteTaskProgress(
                        source,
                        source.undoCompletion.status,
                      )
                    "
                  >
                    撤销完成
                  </button>
                  <button
                    v-else
                    class="ep-btn-sm"
                    @click="openCalendarTask(item.key)"
                  >
                    查看详情 →
                  </button>
                </div>
              </div>
            </template>
          </div>
          <button v-if="visible.length" class="records" @click="showRecords">
            全部任务记录 ›
          </button>
        </article>
        <article
          v-if="!mockEnabled && remoteDraft && showDraft && !needsUpdate"
          id="plan-controls"
          class="ep-card plan-version-card"
        >
          <div
            v-if="remoteDraft && showDraft"
            id="draft-decision"
            class="plan-draft-box ep-fields"
          >
            <div class="ep-card-head">
              <strong>待确认草案</strong>
              <span
                class="ep-badge"
                :data-state="
                  remoteDraft.feasibility === 'feasible' ? 'ready' : undefined
                "
                >{{
                  feasibilityLabels[remoteDraft.feasibility] ??
                  remoteDraft.feasibility
                }}</span
              >
            </div>
            <div
              :key="remoteDraft.draftId"
              class="ep-scroll-list draft-scroll ep-fields"
              role="region"
              aria-label="草案详情与计划差异"
              tabindex="0"
            >
              <dl class="plan-draft-meta">
                <dt>规划方式</dt>
                <dd>
                  {{ draftModeLabels[remoteDraft.mode] ?? remoteDraft.mode }}
                </dd>
              </dl>
              <form
                v-if="editableTasks.length && !remoteDraft.stale"
                class="ep-fields"
                @submit.prevent="adjustRemoteTask"
              >
                <label
                  >选择需要改期的任务
                  <AppSelect
                    v-model="editTaskKey"
                    aria-label="改期任务"
                    :options="
                      editableTasks.map((task) => ({
                        label: task.title,
                        value: task.taskKey,
                      }))
                    "
                    :disabled="busy"
                    @change="chooseTaskTime(String($event))"
                  />
                </label>
                <div class="draft-time-fields">
                  <label
                    >日期
                    <input
                      v-model="editDay"
                      type="date"
                      required
                      :disabled="!editTaskKey || busy"
                  /></label>
                  <label
                    >开始时间
                    <input
                      v-model="editTime"
                      type="time"
                      required
                      :disabled="!editTaskKey || busy"
                  /></label>
                  <button
                    type="submit"
                    :disabled="busy || !editTaskKey || !editDay || !editTime"
                  >
                    校验改期
                  </button>
                </div>
              </form>
              <details
                v-if="
                  remoteDraft.conflicts.length ||
                  remoteDraft.unscheduledTasks.length
                "
              >
                <summary>查看未安排原因</summary>
                <div
                  v-if="remoteDraft.conflicts.length"
                  class="ep-error"
                  role="alert"
                >
                  <strong>排程冲突（不可发布）：</strong>
                  <ul class="ep-list">
                    <li
                      v-for="(conflict, idx) in remoteDraft.conflicts"
                      :key="idx"
                    >
                      {{ formatConflictCode(conflict.code) }} ·
                      {{ conflict.date ?? "全局" }} · 任务：{{
                        conflict.taskKeys.map(draftTaskTitle).join("、")
                      }}
                    </li>
                  </ul>
                </div>
                <div v-if="remoteDraft.unscheduledTasks.length">
                  <strong>未排入任务：</strong>
                  <ul class="ep-list">
                    <li
                      v-for="item in remoteDraft.unscheduledTasks"
                      :key="item.taskKey"
                    >
                      {{ item.title }}（{{
                        formatUnscheduledReason(item.reasonCode)
                      }}：{{ item.reason }}）
                    </li>
                  </ul>
                </div>
              </details>
              <div
                v-if="remoteDraft.diff.length || remote"
                class="draft-diff-wrap"
              >
                <div class="draft-change-summary">
                  <span
                    v-for="row in changeSummary"
                    :key="row.label"
                    class="draft-change-pill"
                  >
                    {{ row.label }} <strong>{{ row.count }}</strong> 项
                  </span>
                </div>
                <template v-if="changedDiffRows.length">
                  <strong>与现行计划差异：</strong>
                  <ul class="ep-list">
                    <li v-for="diff in changedDiffRows" :key="diff.taskKey">
                      <strong>{{ draftTaskTitle(diff.taskKey) }}</strong> ·
                      {{ diffChangeLabels[diff.change] ?? diff.change }} ·
                      {{ diff.reason }}
                    </li>
                  </ul>
                </template>
              </div>
            </div>
            <div class="plan-draft-actions">
              <p v-if="!canPublish && !busy" class="ep-muted">
                请先调整学习时间或任务安排，再确认发布。
              </p>
              <button
                class="primary"
                type="button"
                :disabled="
                  blocked || !remoteDraft.canConfirm || remoteDraft.stale
                "
                @click="handleConfirmRemoteDraft"
              >
                确认并发布正式计划
              </button>
              <button
                type="button"
                class="tone-danger"
                :disabled="blocked"
                @click="handleRejectRemoteDraft"
              >
                放弃草案
              </button>
            </div>
          </div>
        </article>

        <article
          v-if="mockEnabled"
          id="plan-controls"
          class="ep-card plan-version-card"
        >
          <header class="ep-card-head">
            <h2>计划版本</h2>
            <span
              class="ep-badge"
              :data-state="version ? 'ready' : undefined"
              >{{ version ? "已应用 V" + version : "待确认" }}</span
            >
          </header>

          <div v-if="version" class="plan-version-row">
            <strong>V{{ version }} 正式计划</strong>
            <small>当前生效安排</small>
          </div>

          <div
            v-if="draft && showDraft"
            id="draft-decision"
            class="plan-draft-box ep-fields"
          >
            <div class="ep-card-head">
              <strong>草案参数校验</strong>
              <span class="ep-badge">本地演示</span>
            </div>
            <div
              class="ep-scroll-list draft-scroll ep-fields"
              role="region"
              aria-label="草案参数"
              tabindex="0"
            >
              <label
                >每日可学习分钟数<input
                  v-model.number="dailyMinutes"
                  type="number"
                  min="15"
                  max="720"
              /></label>
              <label
                >调整首项未完成任务开始时间<input
                  type="time"
                  @change="adjustFirst"
              /></label>
              <ul v-if="issues.length" class="ep-error" role="alert">
                <li v-for="message in issues" :key="message">{{ message }}</li>
              </ul>
            </div>
            <div class="plan-draft-actions">
              <button
                class="primary"
                type="button"
                :disabled="issues.length > 0"
                @click="confirm"
              >
                确认并应用草案
              </button>
              <button type="button" class="tone-danger" @click="reject">
                放弃草案
              </button>
            </div>
          </div>

          <div class="plan-version-links">
            <RouterLink
              class="ep-button tone-teal plan-shortcut-btn"
              to="/availability"
              ><Timer
                class="ep-icon"
                aria-hidden="true"
              />配置可用时间</RouterLink
            >
            <RouterLink
              class="ep-button tone-amber plan-shortcut-btn"
              to="/consents"
              ><Lock class="ep-icon" aria-hidden="true" />模型授权</RouterLink
            >
          </div>
        </article>
      </div>
    </div>
    <TaskUndoToast
      :message="undoToastMessage"
      :can-undo="Boolean(undoToastTask?.undoCompletion)"
      :busy="busy"
      @undo="
        undoToastTask?.undoCompletion &&
        handleRemoteTaskProgress(
          undoToastTask,
          undoToastTask.undoCompletion.status,
        )
      "
      @dismiss="
        undoToastTaskKey = '';
        undoToastMessage = '';
      "
    />
  </section>
</template>

<style scoped>
.plan-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(260px, 23vw, 340px);

  gap: 18px;
  align-items: start;
}
.plan-layout > *,
.plan-sidebar {
  min-width: 0;
}
.plan-sidebar .ep-card {
  margin-top: 0;
}
.plan-sidebar {
  display: grid;
  gap: var(--space-4);
}
#plan-controls {
  scroll-margin-top: 80px;
}
.ep-card.plan-version-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  padding: 16px;
  gap: 14px;
}
.plan-generation {
  margin-bottom: 16px;
  display: grid;
  gap: var(--space-3);
}
.plan-course-scope {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 18px;
  min-width: 0;
  margin: 0;
  padding: 12px 0 14px;
  border: 0;
  border-bottom: 1px solid var(--line-soft);
}
.plan-course-scope legend {
  padding: 0;
  font-size: var(--text-caption);
  font-weight: 650;
  color: var(--ink);
}
.plan-course-scope label {
  min-height: 30px;
  cursor: pointer;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--ink);
  font-size: var(--text-ui);
}
.plan-course-scope small {
  color: var(--muted);
  line-height: 1.5;
}
.plan-consent-required {
  color: var(--danger);
  background: var(--danger-soft);
  border-color: var(--danger-line);
}
.plan-consent-recovery {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.plan-consent-recovery p {
  margin: 5px 0 0;
}
.plan-view-tabs {
  width: 100%;
}
.plan-version-select {
  display: grid;
  gap: 6px;
  font-size: var(--text-caption);
  font-weight: 600;
  color: var(--muted);
}
.plan-version-row {
  padding: 10px 12px;
  border-radius: var(--radius-control);
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
.plan-version-row strong,
.plan-version-row small {
  display: block;
}
.plan-version-row strong {
  font-size: var(--text-ui);
}
.plan-version-row small {
  margin-top: 2px;
  color: var(--muted);
  font-size: var(--text-caption);
}
.plan-draft-box {
  height: clamp(320px, 70dvh, 640px);
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 12px;
}
.plan-draft-box > .ep-card-head {
  margin: 0;
}
.draft-scroll.ep-scroll-list {
  max-height: none;
  overscroll-behavior-y: contain;
  scrollbar-gutter: stable;
  padding: 12px;
  border-radius: 10px;
  background: var(--surface-alt);
}
.draft-scroll,
.draft-scroll :is(form, label, .draft-diff-wrap, ul) {
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
}
.draft-scroll:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.draft-scroll summary {
  color: var(--accent);
  cursor: pointer;
}
.draft-scroll details[open] > div {
  margin-top: 12px;
}
.draft-scroll .ep-list li + li {
  border-top: 1px solid var(--line);
  padding-top: 8px;
}
.draft-time-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 136px), 1fr));
  gap: 10px;
}
.draft-time-fields input {
  width: 100%;
  min-width: 0;
}
.draft-time-fields button {
  grid-column: 1 / -1;
}
.plan-draft-meta {
  display: grid;
  grid-template-columns: 1fr auto;
  margin: 0;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line-soft);
  font-size: var(--text-caption);
}
.plan-draft-meta dt {
  color: var(--muted);
}
.plan-draft-meta dd {
  margin: 0;
  font-weight: 600;
}
.plan-draft-actions {
  display: grid;
  gap: var(--space-2);
  align-items: center;
}
.plan-draft-actions p {
  margin: 0;
  font-size: var(--text-caption);
}
@media (max-height: 460px) {
  .plan-draft-box {
    height: max(240px, calc(100dvh - 64px));
    gap: 6px;
  }
  .plan-draft-actions {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .plan-draft-actions p {
    grid-column: 1 / -1;
  }
}
.plan-draft-actions button {
  width: 100%;
}
.plan-version-links {
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: var(--space-2);
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.plan-shortcut-btn {
  width: 100%;
  min-height: 38px;
  padding-inline: 10px;
  box-shadow: var(--shadow);
}
.plan-shortcut-btn:hover {
  box-shadow: var(--shadow);
}
.plan-pending.ep-card-glow {
  --glow-tone: color-mix(in srgb, var(--warning) 62%, var(--accent));
  --glow-surface: color-mix(in srgb, var(--warning) 9%, var(--surface));
  color: var(--warning);
  margin-bottom: 16px;
}
.update-notice {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 14px;
  padding: 18px 22px;
}
.update-notice > .ep-icon {
  width: 24px;
  height: 24px;
}
.update-notice h2 {
  margin: 0;
  color: var(--ink);
  font-size: 17px;
}
.update-notice p {
  margin: 4px 0 0;
  color: var(--ink);
  font-size: 14px;
  line-height: 1.6;
}
@media (max-width: 760px) {
  .update-notice {
    grid-template-columns: auto 1fr;
    padding: 14px;
    gap: 10px;
  }
  .update-notice button {
    grid-column: 2;
    justify-self: start;
  }
}
.plan-task-details li {
  scroll-margin-block: 100px;
}
.plan-task-details .task-located {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 6%, var(--surface));
}
.plan-task-details {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.plan-task-details summary {
  cursor: pointer;
  font-size: var(--text-ui);
  font-weight: 600;
  color: var(--accent);
}
.plan-task-filter {
  margin-top: 10px;
  max-width: 320px;
}
.task-pagination {
  margin-top: 12px;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.task-jump {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--muted);
}
.task-jump .ep-control {
  width: 4.5rem;
  min-height: var(--control-sm);
  padding: 4px 8px;
}
.plan-week {
  display: grid;
  gap: 6px;
}
.plan-ring {
  padding: 7px;
  border-radius: 50%;
  background: conic-gradient(
    var(--accent-fill) var(--completion),
    var(--line) 0
  );
}
.plan-ring > div {
  height: 100%;
  display: grid;
  place-content: center;
  text-align: center;
  border-radius: 50%;
  background: var(--surface);
}
.plan-ring strong {
  font-size: 22px;
  line-height: 1.15;
}

.planner-head {
  margin-bottom: 10px;
}
.plan-tabs,
.calendar-tools,
.legend,
.agenda header,
.progress-row,
.metrics,
.views,
.legend span {
  display: flex;
  align-items: center;
  gap: 8px;
}
.plan-tabs {
  border-bottom: 1px solid var(--line);
  margin: 0 0 16px;
  gap: 18px;
}
.plan-tabs button,
.legend button,
.records {
  border: 0;
  background: none;
  box-shadow: none;
  padding: 6px 2px;
  color: var(--muted);
}
.plan-tabs button[aria-pressed="true"] {
  color: var(--accent);
  box-shadow: 0 2px var(--accent);
  border-radius: 0;
  font-weight: 700;
}
.plan-tabs span {
  background: var(--warning-soft);
  color: var(--warning);
  border: 1px solid var(--amber-line);
  border-radius: 12px;
  padding: 1px 6px;
}
.plan-tabs button[aria-haspopup],
.views,
.legend button,
.records {
  margin-left: auto;
}
.plan-calendar.ep-card,
.agenda.ep-card,
.plan-week.ep-card {
  padding: 16px;
  min-width: 0;
}
.plan-calendar h2,
.agenda h2,
.plan-week h2 {
  font-size: 16px;
  margin: 0;
}
.calendar-tools,
.legend {
  flex-wrap: wrap;
}
.calendar-tools button {
  padding: 4px 9px;
  min-height: 32px;
}
.views {
  gap: 0;
  border: 1px solid var(--line);
  border-radius: 7px;
}
.views button {
  border: 0;
  box-shadow: none;
  padding-inline: 14px;
}
.views button[aria-pressed="true"] {
  background: var(--accent-fill);
  color: white;
}
.legend {
  margin: 8px 0;
  font-size: 13px;
  gap: 14px;
}
.legend span {
  overflow-wrap: anywhere;
}
.legend em {
  width: 30px;
  height: 17px;
  background: var(--input-line);
  border-radius: 16px;
  padding: 2px;
}
.legend em:before {
  content: "";
  display: block;
  width: 13px;
  height: 13px;
  background: white;
  border-radius: 50%;
}
.legend [aria-checked="true"] em {
  background: var(--accent-fill);
}
.legend [aria-checked="true"] em:before {
  margin-left: auto;
}
.course-0,
:deep(.fc-event.course-0) {
  --dot: #356be5;
  --wash: #e3edff;
  --tone: #163879;
}
.course-1,
:deep(.fc-event.course-1) {
  --dot: #12ac98;
  --wash: #d8f6f1;
  --tone: #075f53;
}
.course-2,
:deep(.fc-event.course-2) {
  --dot: #9163da;
  --wash: #f0e8fc;
  --tone: #502985;
}
.course-3,
:deep(.fc-event.course-3) {
  --dot: #e08b24;
  --wash: #fff1d8;
  --tone: #744410;
}
.legend i,
.agenda i {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--dot);
}
.plan-calendar-shell {
  overflow: auto;

  border-radius: 8px;
}
.plan-calendar-shell :deep(.fc) {
  --fc-border-color: var(--line);
  --fc-page-bg-color: var(--surface);
  --fc-today-bg-color: light-dark(#eff5ff, #171e28);
  font-size: 12px;
}
.plan-calendar-shell :deep(.fc-col-header-cell) {
  padding: 10px 0;
  background: var(--surface-alt);
}
.plan-calendar-shell :deep(.fc-day-today .fc-col-header-cell-cushion) {
  background: var(--accent-fill);
  border-radius: 14px;
  color: white;
  padding: 3px 7px;
}
.plan-calendar-shell :deep(.fc-timegrid-slot) {
  height: 36px;
}
.plan-calendar-shell :deep(.fc-timegrid-slot-label) {
  color: var(--muted);
  padding: 0 4px;
}
.plan-calendar-shell :deep(.fc-event) {
  --event-ink: light-dark(
    var(--tone),
    color-mix(in srgb, var(--dot) 32%, white)
  );
  background: light-dark(
    var(--wash),
    color-mix(in srgb, var(--dot) 22%, var(--surface))
  );
  border: 1px solid color-mix(in srgb, var(--dot) 35%, transparent);
  border-radius: 7px;
  overflow: hidden;
}
.plan-calendar-shell :deep(.fc-timegrid-event-harness > .fc-timegrid-event) {
  margin: 1px 2px 3px 1px;
}
.plan-calendar-shell :deep(.fc-event.exam-event) {
  --dot: #c42d40;
  --tone: #a31326;
  --wash: #ffe0e4;
}
.exam-legend {
  color: var(--danger, #bd293a);
  font-weight: 650;
}
.plan-calendar-shell :deep(.exam-label) {
  white-space: normal;
  cursor: default;
}
.plan-calendar-shell :deep(.calendar-task-content strong) {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.28;
}
.task-record {
  background: color-mix(
    in srgb,
    var(--accent, #3868cf) 6%,
    var(--surface-elevated)
  );
}
.task-issue {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: var(--text-caption);
}
.task-record[data-completed="true"] {
  background: var(--surface-alt);
  color: var(--muted);
}
.task-record[data-completed="true"] > span:first-child,
.plan-calendar-shell :deep(.task-done strong) {
  text-decoration: line-through;
  text-decoration-thickness: 1px;
}
.plan-calendar-shell :deep(.task-done) {
  opacity: 0.65;
}
.plan-calendar-shell :deep(.task-optional) {
  border-style: dashed;
}
.plan-calendar-shell :deep(.fc-event-main) {
  display: flex;
  align-items: stretch;
  width: 100%;
  min-width: 0;
  min-height: 0;
}
.plan-calendar-shell :deep(.calendar-task-content) {
  width: 100%;
  flex: 1;
  min-height: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 0 4px;
  overflow: hidden;
  background: transparent;
  box-shadow: none;
  border: 0;
  border-radius: 0;
  color: var(--event-ink);
  text-align: center;
  font-size: 12px;
}
.plan-calendar-shell :deep(.calendar-task-content strong) {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  text-wrap: balance;
  overflow: hidden;
  max-height: 100%;
  font-weight: 650;
}
.plan-calendar-shell :deep(button.calendar-task-content:hover) {
  background: color-mix(in srgb, var(--dot) 12%, transparent);
}
.plan-calendar-shell :deep(button.calendar-task-content:focus-visible) {
  outline: 2px solid var(--event-ink);
  outline-offset: -2px;
}
.plan-ring {
  width: 88px;
  height: 88px;
  margin: 0;
}
.progress-row,
.metrics {
  justify-content: space-around;
  margin-top: 10px;
}
.metrics {
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
.metrics > div,
.progress-row > div + div {
  width: 46%;
  padding-left: 12px;
}
.metrics > div + div,
.progress-row > div + div {
  border-left: 1px solid var(--line);
}
.plan-sidebar small {
  color: var(--muted);
  font-size: 12px;
}
.plan-week b {
  display: block;
  font-size: 18px;
  margin-top: 4px;
}
.agenda header {
  justify-content: space-between;
  margin-bottom: 14px;
}
.agenda-list {
  max-height: min(42dvh, 22rem);
}
.agenda-item {
  border: 1px solid var(--line);
  border-radius: 8px;
  overflow: hidden;
}
.agenda-item + .agenda-item {
  margin-top: 8px;
}
.agenda-item.picked {
  background: var(--soft);
  border-color: var(--soft-line);
}
.agenda-pick {
  display: grid;
  width: 100%;
  grid-template-columns: auto 1fr auto;
  gap: 3px 7px;
  border: none;
  box-shadow: none;
  background: none;
  text-align: left;
  padding: 11px;
  white-space: normal;
}
.agenda-pick strong {
  overflow-wrap: anywhere;
  min-width: 0;
  font-size: 13px;
}
.agenda-pick small {
  grid-column: 2/4;
}
.agenda-pick span {
  grid-area: 1/3;
  color: var(--accent);
  font-size: 11px;
}
.agenda-item .ep-actions {
  padding: 0 10px 10px;
}
.agenda-history-title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin: 14px 0 8px;
  color: var(--muted);
  font-size: 12px;
}
.agenda-history-title strong {
  color: var(--text);
  font-size: 13px;
}
.agenda-item[data-completed="true"] {
  background: var(--surface-alt);
  color: var(--muted);
}
.agenda-item[data-completed="true"] .agenda-pick strong {
  text-decoration: line-through;
  text-decoration-thickness: 1px;
}
.agenda-item[data-completed="true"] .agenda-pick span {
  color: var(--muted);
}
.records {
  display: flex;
  color: var(--accent);
  margin-top: 8px;
}
.plan-task-details,
#draft-decision {
  scroll-margin-top: 85px;
}
@media (max-width: 1040px) {
  .plan-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 700px) {
  .plan-tabs {
    gap: 10px;
  }
  .plan-tabs button {
    font-size: 12px;
  }
  .calendar-tools h2 {
    font-size: 14px;
  }
  .calendar-tools {
    gap: 5px;
  }
  .plan-calendar.ep-card {
    padding: 10px;
  }
  .plan-consent-recovery {
    flex-direction: column;
  }
}

.plan-calendar-shell :deep(.fc table) {
  margin: 0;
  border-spacing: 0;
  border-radius: 0;
  box-shadow: none;
}
.plan-calendar-shell :deep(.fc td),
.plan-calendar-shell :deep(.fc th) {
  padding: 0;
}
.plan-calendar-shell :deep(.fc th.fc-col-header-cell) {
  padding: 10px 0;
}
.plan-calendar-shell :deep(.fc .fc-timegrid-slot-label) {
  padding: 0 4px;
}
.plan-calendar-shell :deep(.fc-timegrid-slot) {
  height: 36px;
}
.plan-calendar-shell :deep(.fc-event .calendar-task-content) {
  min-width: 0;
  min-height: 0;
}
.plan-calendar-shell :deep(.fc-timegrid-event-short strong) {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 14px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.plan-calendar-shell :deep(.fc-timegrid-event-harness) {
  margin-bottom: 1px;
}
@media (max-width: 700px) {
  .plan-calendar-shell :deep(.fc:has(.fc-timeGridWeek-view)) {
    min-width: 590px;
  }
}

.plan-panel[open] {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  padding: 24px;
  max-width: calc(100vw - 28px);
  overflow: auto;
}
.plan-panel.drawer[open] {
  margin: 0 0 0 auto;
  width: min(420px, 100vw);
  height: 100dvh;
  max-height: 100dvh;
  border-radius: 14px 0 0 14px;
  align-content: start;
}
.plan-panel .ep-card-head {
  margin: 0;
}
.plan-panel h2 {
  font-size: 20px;
  margin: 0;
}
.plan-panel .panel-close {
  font-size: 24px;
  background: none;
  border: 0;
  box-shadow: none;
  min-height: 32px;
  padding: 0 6px;
}
.plan-panel .plan-generation {
  margin: 0;
  min-width: 0;
  gap: 16px;
}
.plan-panel footer,
.version-entry {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: flex-end;
}
.plan-panel footer {
  border-top: 1px solid var(--line);
  padding-top: 16px;
}
.plan-panel input:not([type="checkbox"]) {
  width: 100%;
  min-width: 0;
  min-height: 42px;
  display: block;
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  font: inherit;
  text-overflow: ellipsis;
}
.move-task-field {
  display: grid;
  gap: 8px;
  min-width: 0;
}
.move-task-label {
  font-weight: 600;
}
.move-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.plan-panel label {
  min-width: 0;
  font-weight: 600;
}
.panel-hint,
.time-summary,
.version-entry {
  background: var(--surface-alt);
  border-radius: 9px;
  padding: 14px;
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
}
.panel-hint {
  background: var(--soft);
  color: var(--accent);
  border: 1px solid var(--soft-line);
}
.time-summary {
  max-height: 180px;
  overflow: auto;
}
.time-summary small,
.version-entry small {
  display: block;
  color: var(--muted);
}
.version-entry {
  justify-content: space-between;
}
.plan-panel button.active-version {
  text-align: left;
  height: auto;
  background: var(--positive-soft);
  color: var(--positive);
  border-color: var(--teal-line);
}
.plan-version-card summary {
  cursor: pointer;
  color: var(--accent);
}
@media (max-width: 520px) {
  .plan-panel[open] {
    padding: 16px;
  }
  .move-fields {
    grid-template-columns: 1fr;
  }
  .plan-panel .plan-version-links {
    grid-template-columns: 1fr;
  }
}
#plan-title {
  scroll-margin-top: 88px;
}
.plan-panel:not([open]) {
  display: none;
}
.plan-panel .plan-version-links:has(> :only-child) {
  grid-template-columns: 1fr;
}
.task-popover {
  margin: auto;
  width: min(460px, calc(100vw - 32px));
  padding: 22px;
}
.task-issue {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.ep-badge[data-tone="warning"] {
  background: var(--warning-soft);
  color: var(--warning);
  border-color: var(--amber-line);
}
.ep-badge[data-tone="danger"] {
  background: var(--danger-soft);
  color: var(--danger);
  border-color: var(--danger-line);
}
.draft-diff-wrap {
  display: grid;
  gap: 8px;
}
.draft-change-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.draft-change-pill {
  padding: 4px 8px;
  border-radius: 6px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
  font-size: var(--text-caption);
  color: var(--muted);
}
.draft-change-pill strong {
  color: var(--ink);
}
</style>
