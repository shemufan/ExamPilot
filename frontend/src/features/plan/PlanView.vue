<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import {
  chooseDraft,
  pastVersions,
  nextView,
  moveStart,
} from "./planNavigation";
import { taskReading as readingLink } from "../../workspace/studyLinks";
import { useRoute, useRouter } from "vue-router";
import {
  calendarSlotHeights,
  examEvents,
  firstStudyDay,
  pendingFirst,
  splitHistoryTasks,
  taskPageForIndex,
  taskRecordPage,
} from "./calendarDisplay";
import TaskOverview from "./TaskOverview.vue";
import FullCalendar from "@fullcalendar/vue3";
import dayGrid from "@fullcalendar/daygrid";
import timeGrid from "@fullcalendar/timegrid";
import interaction from "@fullcalendar/interaction";
import type { CalendarOptions, DatesSetArg } from "@fullcalendar/core";
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  Check,
  Checked,
  Clock,
  FolderOpened,
  Lock,
  MagicStick,
  Refresh,
  Setting,
  Timer,
  VideoPlay,
  Warning,
} from "@element-plus/icons-vue";
import zhCn from "@fullcalendar/core/locales/zh-cn";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { canStudy, taskBadgeTone, taskLabel } from "../../workspace/studyLinks";
import { showToast } from "../../workspace/toast";
import { manualPreview } from "./manualPreview";
import AppSelect from "../../components/AppSelect.vue";
import TaskUndoToast from "../../components/TaskUndoToast.vue";
import { useCourses } from "../../workspace/courses";
import { useSession } from "../../workspace/session";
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
import {
  notifyJobSubmitted,
  getJob,
  retryJob,
  cancelJob,
} from "../materials/data";
import { getAvailability } from "../availability/data";
import { checkPlanningTime } from "./planningTime";
import {
  consentCoversCourses,
  findActiveConsent,
  listActiveConsentsByPurpose,
} from "../consents/data";
import ConsentAction from "../consents/ConsentAction.vue";
import { createCourseQuestion, getCourseQuestion } from "../tutor/api";
import PlanCopilotChat, {
  type ChatMode,
  type ChatTurn,
} from "./PlanCopilotChat.vue";
import PlanLibraryPanel from "./PlanLibraryPanel.vue";
import {
  PLAN_JOB_STAGE_ORDER,
  planningHistory,
  buildAssistantPlanSummary,
  defaultPlanNameForCourses,
  describePlanningStage,
  formatCourseQuestionReply,
  isCourseExamExpired,
  partitionPlanCourses,
  planDisplayName,
  taskVisualTone,
} from "./courseScope";
import {
  activatePlanVersion,
  clearPlanChatMessages,
  confirmPlanDraft,
  createManualAdjustmentDraft,
  getCurrentPlan,
  getPlanDraft,
  getPlanVersion,
  listPlanChatMessages,
  listPlanDrafts,
  listPlanVersions,
  patchPlanDraft,
  rejectPlanDraft,
  renamePlanVersion,
  PlanConsentRequired,
  requestInitialPlan,
  requestReplan,
  routePlanChat,
  savePlanChatMessage,
  updateTaskProgress,
} from "./api";
import {
  chatTurnToCreateRequest,
  clearAllCachedPlanChats,
  clearInFlightPlanJob,
  getCachedPlanChat,
  getInFlightPlanJob,
  getLastPlanChatVersionId,
  invalidateCachedPlanChat,
  isThreadCleared,
  markThreadCleared,
  planChatMessageToTurn,
  setCachedPlanChat,
  setInFlightPlanJob,
  setLastPlanChatVersionId,
} from "./chatHistory";
import {
  buildSwitchAwareErrorGuidance,
  computeProactiveSwitchRisk,
  evaluatePlanExecutionGuard,
  evaluateQaModeOnPlanGuard,
  isPlanAllCompleted,
  type SwitchGuardAction,
} from "./chatGuards";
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
type RailTab = "chat" | "issues" | "tasks" | "plans";

const { courses, selected, select, refresh: loadCourses } = useCourses();
const { user: sessionUser } = useSession();
const router = useRouter();
const route = useRoute();

const expandedTasks = ref(false);
import LearningQuiz from "../assessment/LearningQuiz.vue";
import {
  useMemory,
  dateLabel,
  dismiss as dismissSuggestion,
  resultLink,
  reviewRevision,
  type MemoryRow,
} from "../assessment/memory";
const learningQuiz = ref<InstanceType<typeof LearningQuiz>>();
const remote = ref<Schema["PlanVersion"] | null>(null);
const { rows: memoryRows } = useMemory(() => remote.value);
const suggestion = computed(() => memoryRows.value.find((r) => r.suggest));
function ignoreReview(row: MemoryRow) {
  dismissSuggestion(row.key);
  reviewRevision.value++;
}
async function previewReview(row: MemoryRow) {
  const plan = remote.value;
  if (!plan || busy.value) return;
  if (!row.task) {
    scopeMode.value = "continue";
    planCourseIds.value = [...plan.courseIds];
    await nextTick();
    await handleChatSend({
      instruction:
        "根据最新测验，为「" +
        row.title +
        "」补充一次间隔巩固，保留已完成进度和未完成任务。",
      forcePlan: true,
      bypassGuard: activePlanAllCompleted.value,
    });
    return;
  }
  busy.value = true;
  try {
    const base = await createManualAdjustmentDraft(
      plan.courseIds,
      plan.id,
      crypto.randomUUID(),
      { planName: plan.name ?? undefined },
    );
    const adjusted = await patchPlanDraft(
      base.draftId,
      base.revision,
      [{ taskKey: row.task.taskKey, fixedStartAt: null }],
      crypto.randomUUID(),
    );
    remoteDraft.value = adjusted;
    switchView(true);
    railOpen.value = true;
    railTab.value = "issues";
    await nextTick();
    showDecision();
  } catch (e) {
    error.value = formatError(e, "无法生成巩固草案，请核对考期和未完成任务。");
  } finally {
    busy.value = false;
  }
}
const remoteDraft = ref<Schema["PlanDraft"] | null>(null);
const openDrafts = ref<Schema["PlanDraftSummary"][]>([]);
const remoteVersions = ref<Schema["PlanVersionSummary"][]>([]);
const calendarRef = ref<InstanceType<typeof FullCalendar> | null>(null);
const showCompletedHistory = ref(false);
const planCourseIds = ref<string[]>([]);
const planNameInput = ref("");
const chatMode = ref<ChatMode>("auto");
const scopeMode = ref<"continue" | "fresh">("fresh");
const planConsentReady = ref<boolean | null>(null);
const consentCheckFailed = ref(false);
const activePlanConsents = ref<Schema["ModelConsent"][]>([]);
const recoveryConsent = ref<InstanceType<typeof ConsentAction>>();
const consentRecovery = ref<{
  aiTurnId: string;
  instruction: string;
  courseIds: string[];
  chosenName: string;
  context: string;
}>();
const recoveryContext = computed(() =>
  JSON.stringify([
    sessionUser.value?.id,
    remote.value?.id,
    scopeMode.value,
    [...planCourseIds.value].sort(),
    activeChatPlanVersionId.value,
  ]),
);

const viewingHistory = ref<Schema["PlanVersion"] | null>(null);
const pendingJobId = ref("");
const pendingQaJobId = ref("");
const failedJob = ref<Schema["FailedJob"] | null>(null);
const availability = ref<Schema["Availability"] | null>(null);
const checkingTime = ref(false);
const timeError = ref("");
const checkedAt = ref(Date.now());
const pendingJobStatus = ref("");
const cancellingPlan = ref(false);
async function cancelPlan() {
  const id = pendingJobId.value;
  if (!id || cancellingPlan.value) return;
  cancellingPlan.value = true;
  try {
    await cancelJob(id, crypto.randomUUID());
    if (pendingJobId.value === id)
      showToast("已请求取消，正在核对任务状态", "info");
  } catch (cause) {
    if (pendingJobId.value === id)
      error.value = formatError(cause, "无法取消任务，请稍后重试。");
  } finally {
    cancellingPlan.value = false;
  }
}
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");

// Reclaim-style persistent right drawer & vertical icon rail
const railOpen = ref(true);
const railTab = ref<RailTab>("chat");

// Header inline rename for active plan or draft
const editingHeaderName = ref(false);
const headerRenameDraft = ref("");
const headerRenameInputRef = ref<HTMLInputElement | null>(null);

// Conversational Copilot state & live thinking/streaming timers
const chatTurns = ref<ChatTurn[]>([]);
const chatHistoryLoading = ref(false);
const creatingFreshThread = ref(false);
const activeAssistantTurnId = ref("");
const activeTurnTargetVersionId = ref<string | null>(null);
const activeInstruction = ref("");
let chatLoadSeq = 0;
let elapsedTimer: ReturnType<typeof setInterval> | undefined;
let streamTimer: ReturnType<typeof setInterval> | undefined;
const revealTimers: Array<ReturnType<typeof setTimeout>> = [];
const pendingRevealByTurn = new Map<
  string,
  { steps: string[]; fullText: string }
>();
const mockTimers: Array<ReturnType<typeof setTimeout>> = [];

const dailyMinutes = browserState(
  "ep-demo-daily-minutes",
  180,
  mockEnabled ? "localStorage" : undefined,
);
const showDraft = ref(mockEnabled && draft.value !== null);
const editTaskKey = ref("");
const editDay = ref("");
const editTime = ref("");
const draftPanelName = ref("");

const courseBuckets = computed(() => partitionPlanCourses(courses.value));
const plannableCourses = computed(() => courseBuckets.value.plannable);
const expiredCourses = computed(() => courseBuckets.value.expired);
const unscheduledCourses = computed(() => courseBuckets.value.unscheduled);

const courseNameMap = computed<Record<string, string>>(() =>
  Object.fromEntries(courses.value.map((course) => [course.id, course.name])),
);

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
    kind: item.kind,
    priority: item.priority,
    reason: item.reason,
    dependencyTaskKeys: item.dependencyTaskKeys,
    estimatedMinutes: item.estimatedMinutes,
    overdue: item.overdue,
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
  plannableCourses.value.filter((course) =>
    planCourseIds.value.includes(course.id),
  ),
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

function parseMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  if (!Number.isFinite(h) || !Number.isFinite(m)) return 0;
  return h * 60 + m;
}

const weeklyAvailableHours = computed(() => {
  const slots = availability.value?.weeklySlots ?? [];
  const totalMinutes = slots.reduce((sum, slot) => {
    const span = parseMinutes(slot.end) - parseMinutes(slot.start);
    return sum + (span > 0 ? span : 0);
  }, 0);
  return Math.round((totalMinutes / 60) * 10) / 10;
});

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

// Keep planCourseIds strictly within plannable (future-exam) courses!
watch(
  [plannableCourses, initialScope],
  ([items, scope], previous) => {
    const available = new Set(items.map((course) => course.id));
    const source =
      scope.length && (previous?.[1] !== scope || !planCourseIds.value.length)
        ? scope
        : planCourseIds.value;
    planCourseIds.value = [
      ...new Set(source.filter((id) => available.has(id))),
    ];
    if (!planCourseIds.value.length && items.length) {
      const initial =
        items.find((course) => course.id === selected.value?.id) ?? items[0];
      if (initial) planCourseIds.value = [initial.id];
    }
  },
  { immediate: true },
);

// Auto-switch to "fresh" standalone plan when user drops an incomplete non-expired course from active plan
watch(
  [planCourseIds, remote],
  ([ids, activePlan]) => {
    if (!activePlan) return;
    const chosen = new Set(ids);
    const omitsActiveIncompleteCourse = activePlan.tasks.some((task) => {
      if (task.status === "completed") return false;
      const course = courses.value.find((c) => c.id === task.courseId);
      if (course && isCourseExamExpired(course)) return false;
      return !chosen.has(task.courseId);
    });
    if (omitsActiveIncompleteCourse && scopeMode.value === "continue") {
      scopeMode.value = "fresh";
    }
  },
  { deep: true },
);

const alternativePlanConsent = computed(() => {
  if (planConsentReady.value !== false) return null;
  const available = new Set(plannableCourses.value.map((course) => course.id));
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
  return ids.map((id) => courseNameMap.value[id] ?? id.slice(0, 8)).join("、");
}

function applyPlanConsentScope(ids: string[]) {
  const valid = new Set(plannableCourses.value.map((c) => c.id));
  planCourseIds.value = ids.filter((id) => valid.has(id));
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
  () => JSON.stringify([...planCourseIds.value].sort()),
  () => {
    failedJob.value = null;
    if (consentRecovery.value) {
      consentRecovery.value = undefined;
      error.value = "";
    }
    void checkPlanConsent([...planCourseIds.value]);
  },
  { immediate: true },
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
    if (target && route.query.details === "1" && remote.value)
      inspectTask(target.key);
    else if (target) await openCalendarTask(target.key);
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
    : activeStudyTasks.value.find((item) => item.taskKey === key)?.kind ===
      "optional_diagnostic";
  if (isDiagnostic && !showDraft.value && !viewingHistory.value) {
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
      planning: remote.value ? "局部调整 / 重新规划" : "生成计划",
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
  consentRecovery.value = undefined;
  if (panel.value === "planning" || panel.value === "settings")
    planCourseIds.value = [...savedScope.value];
  error.value = "";
  dialog.value?.close();
}
function saveSettings() {
  dialog.value?.close();
  showToast("规划课程范围已更新", "success");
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
  if (!preview) {
    creatingFreshThread.value = false;
  }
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

function selectRailTab(tab: RailTab) {
  if (railOpen.value && railTab.value === tab) {
    return;
  }
  railTab.value = tab;
  railOpen.value = true;
}

function toggleRailDrawer() {
  railOpen.value = !railOpen.value;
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
    railOpen.value = true;
    railTab.value = "issues";
    showToast(
      updated.canConfirm
        ? "已生成改期草案，核对后确认发布生效"
        : "改期存在冲突，请查看排程预警",
      updated.canConfirm ? "info" : "warning",
    );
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

const activeStudyTasks = computed<Schema["StudyTask"][]>(() => {
  if (mockEnabled) return [];
  if (showDraft.value && remoteDraft.value) return remoteDraft.value.tasks;
  return (viewingHistory.value ?? remote.value)?.tasks ?? [];
});

const dayTaskRows = computed(() =>
  visible.value
    .filter(
      (item) => dateKey(new Date(item.start)) === dateKey(selectedDay.value),
    )
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start))
    .map((item) => ({
      item,
      source: activeStudyTasks.value.find((t) => t.taskKey === item.key),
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
  });
}

function showDecision() {
  railOpen.value = true;
  railTab.value = "issues";
  void nextTick(() => {
    document
      .getElementById("draft-decision")
      ?.scrollIntoView({ block: "start" });
  });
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

const multipleCoursesInView = computed(() => legend.value.length > 1);

const calendarSlots = computed(() => {
  const heights = calendarSlotHeights(calendarTasks.value, calendarRange.value);
  return ({ date }: { date?: Date }) => {
    if (!date) return {};
    const height =
      heights[date.getHours() * 2 + Math.floor(date.getMinutes() / 30)];
    if (height <= 36) return {};
    const spacer = document.createElement("div");
    spacer.style.height = height + "px";
    spacer.setAttribute("aria-hidden", "true");
    return { domNodes: [spacer] };
  };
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
  slotDuration: "00:30:00",
  slotLabelInterval: "00:30:00",
  slotLaneContent: calendarSlots.value,
  slotEventOverlap: false,
  eventMinHeight: 0,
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
    ...calendarTasks.value.map((item) => {
      const tone = taskVisualTone(item);
      const durationMin = Math.round(
        (Date.parse(item.end) - Date.parse(item.start)) / 60000,
      );
      return {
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
          ...(durationMin < 45 ? ["short-study"] : []),
          `tone-${tone}`,
          item.done
            ? "task-done"
            : item.required
              ? "task-required"
              : "task-optional",
        ],
        extendedProps: {
          course: courseNameMap.value[item.courseId] ?? "",
          hours: clock(item.start) + "–" + clock(item.end),
          done: item.done,
          tone,
          durationMin,
          reason: item.reason ?? "",
        },
      };
    }),
  ],
}));

function formatError(cause: unknown, fallback: string) {
  return formatUserError(cause, fallback);
}

// ============================================================
// Live Thinking & Smooth Streaming Helpers
// ============================================================
function clearThinkingTimers() {
  if (elapsedTimer) {
    clearInterval(elapsedTimer);
    elapsedTimer = undefined;
  }
}

function clearStreamTimer() {
  if (streamTimer) {
    clearInterval(streamTimer);
    streamTimer = undefined;
  }
  while (revealTimers.length) {
    const t = revealTimers.pop();
    if (t) clearTimeout(t);
  }
}

function clearAllMockTimers() {
  while (mockTimers.length) {
    const t = mockTimers.pop();
    if (t) clearTimeout(t);
  }
}

onBeforeUnmount(() => {
  clearThinkingTimers();
  clearStreamTimer();
  clearAllMockTimers();
});

function findTurn(turnId: string) {
  return chatTurns.value.find((item) => item.id === turnId);
}

function startElapsedTicker(turnId: string) {
  clearThinkingTimers();
  elapsedTimer = setInterval(() => {
    const turn = findTurn(turnId);
    if (!turn || turn.status !== "thinking" || !turn.startedAt) {
      clearThinkingTimers();
      return;
    }
    turn.elapsedSeconds = Math.max(0.1, (Date.now() - turn.startedAt) / 1000);
  }, 120);
}

function advanceTurnToStage(
  turnId: string,
  stage: string,
  instruction?: string,
) {
  const turn = findTurn(turnId);
  if (!turn) return;
  turn.activeStage = stage;
  turn.stageHistory = planningHistory(
    turn.stageHistory ?? [],
    stage,
    turn.courseNames ?? [],
    instruction,
  );
}

function completeAllTurnStages(turnId: string, instruction?: string) {
  const turn = findTurn(turnId);
  if (!turn) return;
  turn.activeStage = "save_draft";
  turn.stageHistory = planningHistory(
    turn.stageHistory ?? [],
    "save_draft",
    turn.courseNames ?? [],
    instruction,
    true,
  );
}

function streamAssistantReply(turnId: string, fullText: string) {
  clearThinkingTimers();
  if (streamTimer) {
    clearInterval(streamTimer);
    streamTimer = undefined;
  }
  const turn = findTurn(turnId);
  if (!turn) return;
  turn.content = fullText;
  turn.displayedContent = "";
  turn.status = "streaming";
  if (turn.startedAt) {
    turn.elapsedSeconds = Math.max(0.2, (Date.now() - turn.startedAt) / 1000);
  }
  // Crisp 2x faster typewriter rhythm so streaming feels lively yet readable
  const chunkSize = fullText.length > 360 ? 2 : 1;
  const tickMs = fullText.length > 360 ? 26 : 23;
  let cursor = 0;
  streamTimer = setInterval(() => {
    const target = findTurn(turnId);
    if (!target || target.status !== "streaming") {
      clearStreamTimer();
      return;
    }
    cursor = Math.min(fullText.length, cursor + chunkSize);
    target.displayedContent = fullText.slice(0, cursor);
    if (cursor >= fullText.length) {
      clearStreamTimer();
      pendingRevealByTurn.delete(turnId);
      target.status = "done";
      syncChatTurnsCache();
    }
  }, tickMs);
}

function revealThinkingAndReply(
  turnId: string,
  steps: string[],
  fullText: string,
  options: { persist?: boolean } = {},
) {
  const shouldPersist = options.persist !== false;
  clearThinkingTimers();
  clearStreamTimer();
  const turn = findTurn(turnId);
  if (!turn) return;
  if (turn.startedAt) {
    turn.elapsedSeconds = Math.max(0.2, (Date.now() - turn.startedAt) / 1000);
  }
  const cleanSteps = steps.filter((s) => s.trim().length > 0);
  pendingRevealByTurn.set(turnId, { steps: cleanSteps, fullText });
  turn.content = fullText;
  turn.displayedContent = "";
  turn.thinkingSteps = [];
  turn.thinkingOpen = true;
  turn.status = "streaming";

  if (shouldPersist) {
    // Persist finalized content & reasoning steps immediately so switching routes mid-stream never loses the reply
    void persistTurn(turn, activeTurnTargetVersionId.value, {
      content: fullText,
      thinkingSteps: cleanSteps,
      status: "done",
    });
  }

  if (!cleanSteps.length) {
    revealTimers.push(
      setTimeout(() => {
        streamAssistantReply(turnId, fullText);
      }, 180),
    );
    return;
  }

  cleanSteps.forEach((step, idx) => {
    revealTimers.push(
      setTimeout(() => {
        const target = findTurn(turnId);
        if (!target || target.status !== "streaming") return;
        target.thinkingSteps = [...(target.thinkingSteps ?? []), step];
      }, idx * 375),
    );
  });

  revealTimers.push(
    setTimeout(
      () => {
        const target = findTurn(turnId);
        if (!target || target.status !== "streaming") return;
        streamAssistantReply(turnId, fullText);
      },
      cleanSteps.length * 375 + 190,
    ),
  );
}

function handleSkipStream(turnId: string) {
  clearStreamTimer();
  const turn = findTurn(turnId);
  if (!turn) return;
  const pending = pendingRevealByTurn.get(turnId);
  if (pending) {
    turn.thinkingSteps = pending.steps;
    turn.content = pending.fullText;
    pendingRevealByTurn.delete(turnId);
  }
  turn.displayedContent = turn.content;
  turn.status = "done";
  syncChatTurnsCache();
}

function handleToggleThinking(turnId: string) {
  const turn = findTurn(turnId);
  if (!turn) return;
  turn.thinkingOpen = !turn.thinkingOpen;
}

const activeChatPlanVersionId = computed<string | null>(() => {
  if (mockEnabled) return null;
  if (viewingHistory.value) return viewingHistory.value.id;
  if (creatingFreshThread.value) return null;
  return remote.value?.id ?? null;
});

watch(recoveryContext, () => {
  consentRecovery.value = undefined;
});
const activeThreadLabel = computed(() => {
  if (mockEnabled) return "";
  if (viewingHistory.value)
    return `预览 · ${planDisplayName(viewingHistory.value)}`;
  if (creatingFreshThread.value || !remote.value) return "新建方案";
  return planDisplayName(remote.value);
});

const activePlanAllCompleted = computed(() => isPlanAllCompleted(remote.value));

const switchRisk = computed(() =>
  computeProactiveSwitchRisk({
    chatMode: chatMode.value,
    scopeMode: scopeMode.value,
    activePlan: remote.value,
    viewingHistory: viewingHistory.value,
    selectedCourseIds: planCourseIds.value,
    plannableCourses: plannableCourses.value,
    courseNameMap: courseNameMap.value,
  }),
);

function syncChatTurnsCache(versionId?: string | null) {
  if (mockEnabled) return;
  const targetId =
    versionId !== undefined ? versionId : activeChatPlanVersionId.value;
  setCachedPlanChat(
    sessionUser.value?.id,
    targetId,
    chatTurns.value.filter((item) => !item.transient),
  );
}

async function persistTurn(
  turn: ChatTurn,
  targetPlanVersionId: string | null,
  override?: {
    content?: string;
    thinkingSteps?: string[];
    status?: "done" | "error";
  },
) {
  if (mockEnabled) return;
  const uid = sessionUser.value?.id;
  if (targetPlanVersionId === activeChatPlanVersionId.value) {
    const snapshot = chatTurns.value
      .filter((item) => !item.transient || item.id === turn.id)
      .map((item) =>
        item.id === turn.id
          ? {
              ...item,
              transient: undefined,
              content: override?.content ?? item.content,
              displayedContent: override?.content ?? item.content,
              thinkingSteps: override?.thinkingSteps ?? item.thinkingSteps,
              status:
                override?.status ??
                (item.status === "error" ? "error" : "done"),
            }
          : item,
      );
    setCachedPlanChat(uid, targetPlanVersionId, snapshot);
  }
  try {
    await savePlanChatMessage(
      chatTurnToCreateRequest(turn, targetPlanVersionId, override),
    );
  } catch {
    // Keep local UX responsive even if persistence hits a transient network error.
  }
}

async function loadChatHistoryForVersion(
  versionId: string | null,
  options: {
    force?: boolean;
    fallbackDraft?: Schema["PlanDraft"] | null;
  } = {},
) {
  if (mockEnabled) return;
  const uid = sessionUser.value?.id;
  setLastPlanChatVersionId(uid, versionId);

  const cached = options.force ? undefined : getCachedPlanChat(uid, versionId);
  if (cached !== undefined) {
    chatTurns.value = cached;
    chatHistoryLoading.value = false;
  } else {
    chatTurns.value = [];
    chatHistoryLoading.value = true;
  }

  const seq = ++chatLoadSeq;
  try {
    const res = await listPlanChatMessages(versionId);
    if (seq !== chatLoadSeq) return;
    // Do not overwrite if a live generation started on this exact thread while fetching
    if (
      (pendingJobId.value || pendingQaJobId.value) &&
      activeTurnTargetVersionId.value === versionId
    ) {
      return;
    }
    const loaded = res.items.map(planChatMessageToTurn);
    chatTurns.value = loaded;
    setCachedPlanChat(uid, versionId, loaded);
    if (
      loaded.length === 0 &&
      options.fallbackDraft &&
      !isThreadCleared(uid, versionId)
    ) {
      seedDraftTurnIfNeeded(options.fallbackDraft);
    }
  } catch {
    // Keep cached turns if offline / transient error
  } finally {
    if (seq === chatLoadSeq) {
      chatHistoryLoading.value = false;
    }
  }
}

function handleStartNewPlanChat() {
  if (pendingJobId.value || pendingQaJobId.value) {
    selectRailTab("chat");
    return;
  }
  clearThinkingTimers();
  clearStreamTimer();
  viewingHistory.value = null;
  showDraft.value = false;
  scopeMode.value = "fresh";
  creatingFreshThread.value = true;
  railOpen.value = true;
  railTab.value = "chat";
}

function seedDraftTurnIfNeeded(activeDraft: Schema["PlanDraft"] | null) {
  if (!activeDraft || chatTurns.value.length > 0) return;
  if (!activeDraft.strategySummary && !activeDraft.thinkingSteps?.length)
    return;
  const summary = buildAssistantPlanSummary(activeDraft, courseNameMap.value);
  const courseNames = activeDraft.courseIds.map(
    (id) => courseNameMap.value[id] ?? id.slice(0, 6),
  );
  if (activeDraft.userInstruction) {
    chatTurns.value.push({
      id: "seed-user-" + activeDraft.draftId,
      role: "user",
      createdAt: Date.parse(activeDraft.createdAt) || Date.now(),
      planName: activeDraft.name ?? undefined,
      courseNames,
      content: activeDraft.userInstruction,
    });
  }
  chatTurns.value.push({
    id: "seed-ai-" + activeDraft.draftId,
    role: "assistant",
    createdAt: Date.parse(activeDraft.createdAt) || Date.now(),
    courseNames,
    content: summary,
    displayedContent: summary,
    status: "done",
    stageHistory: PLAN_JOB_STAGE_ORDER.map((stage) => ({
      stage,
      ...describePlanningStage(
        stage,
        courseNames,
        activeDraft.userInstruction ?? undefined,
      ),
      done: true,
    })),
    thinkingSteps: activeDraft.thinkingSteps ?? [],
    thinkingOpen: false,
    draftId: activeDraft.draftId,
  });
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
    const currentId = remote.value?.id ?? null;
    openDrafts.value = drafts.filter(
      (d) =>
        d.status === "draft" && !d.stale && d.basePlanVersionId === currentId,
    );
    remoteVersions.value = versions;
    const requested =
      typeof route.query.draft === "string" ? route.query.draft : undefined;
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
    await loadChatHistoryForVersion(activeChatPlanVersionId.value, {
      fallbackDraft: remoteDraft.value,
    });
    restoreInFlightJobIfNeeded();
  } catch (cause) {
    error.value = formatError(cause, "无法读取正式计划。");
  } finally {
    loading.value = false;
  }
}

function restoreInFlightJobIfNeeded() {
  if (mockEnabled || pendingJobId.value || pendingQaJobId.value) return;
  const uid = sessionUser.value?.id;
  const inFlight = getInFlightPlanJob(uid);
  if (!inFlight) return;
  if (inFlight.targetPlanVersionId !== activeChatPlanVersionId.value) return;

  activeAssistantTurnId.value = inFlight.turnId;
  activeTurnTargetVersionId.value = inFlight.targetPlanVersionId;
  activeInstruction.value = inFlight.instruction;
  if (!findTurn(inFlight.turnId)) {
    const firstStage = inFlight.kind === "qa" ? "course_qa" : "load_snapshot";
    chatTurns.value.push({
      id: inFlight.turnId,
      role: "assistant",
      createdAt: inFlight.startedAt,
      courseNames: inFlight.courseNames,
      originalPrompt: inFlight.instruction,
      content: "",
      displayedContent: "",
      status: "thinking",
      startedAt: inFlight.startedAt,
      elapsedSeconds: Math.max(0.2, (Date.now() - inFlight.startedAt) / 1000),
      activeStage: firstStage,
      stageHistory: [
        {
          stage: firstStage,
          ...describePlanningStage(
            firstStage,
            inFlight.courseNames,
            inFlight.instruction,
          ),
          done: false,
        },
      ],
      thinkingSteps: [],
      thinkingOpen: true,
    });
  }
  startElapsedTicker(inFlight.turnId);
  if (inFlight.kind === "qa") {
    pendingQaJobId.value = inFlight.jobId;
  } else {
    pendingJobId.value = inFlight.jobId;
  }
}

onMounted(() => {
  if (!mockEnabled) {
    const uid = sessionUser.value?.id;
    const lastId = getLastPlanChatVersionId(uid);
    if (lastId !== undefined) {
      const cached = getCachedPlanChat(uid, lastId);
      if (cached && cached.length > 0) {
        chatTurns.value = cached;
      }
    }
  }
  void loadCourses();
  void refresh();
  void checkTime();
  if (route.query.panel === "planning" && !mockEnabled) {
    railOpen.value = true;
    railTab.value = "chat";
    void router.replace({ query: { ...route.query, panel: undefined } });
  }
});

watch(
  () => sessionUser.value?.id,
  (nextId, prevId) => {
    if (!nextId || (prevId && nextId !== prevId)) {
      clearAllCachedPlanChats();
      chatTurns.value = [];
      creatingFreshThread.value = false;
    }
  },
);

watch(activeChatPlanVersionId, (nextId, prevId) => {
  if (mockEnabled || nextId === prevId || loading.value) return;
  clearThinkingTimers();
  clearStreamTimer();
  activeAssistantTurnId.value = "";
  void loadChatHistoryForVersion(nextId, {
    fallbackDraft:
      nextId === (remote.value?.id ?? null) && !creatingFreshThread.value
        ? remoteDraft.value
        : null,
  });
});

watch(
  () => [remote.value?.id, activePlanAllCompleted.value] as const,
  ([, allCompleted]) => {
    if (allCompleted && scopeMode.value === "continue") {
      scopeMode.value = "fresh";
    }
  },
);

watch(
  () => route.query.draft,
  (id) => {
    if (id) void refresh();
  },
);

watch(
  () => remoteDraft.value?.draftId,
  () => {
    editTaskKey.value = "";
    editDay.value = "";
    editTime.value = "";
    draftPanelName.value =
      remoteDraft.value?.name?.trim() ||
      planNameInput.value.trim() ||
      defaultPlanNameForCourses(selectedPlanCourses.value);
  },
  { immediate: true },
);

// Fast 1.2s polling to drive live LangGraph stage progress in the Thinking box!
watch(pendingJobId, (jobId, _, onCleanup) => {
  let active = true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
  });
  pendingJobStatus.value = "";
  if (!jobId || mockEnabled) return;
  let failures = 0;
  let lastProgress = "",
    lastChange = Date.now();
  pendingJobStatus.value = "正在提交排程任务";

  async function tick() {
    try {
      const job = await getJob(jobId);
      if (!active) return;
      pendingJobStatus.value =
        (job.attempt > 1 ? "第 " + job.attempt + " 次尝试 · " : "") +
        describeJob(job);
      const turnId = activeAssistantTurnId.value;
      if (turnId && job.stage) {
        advanceTurnToStage(turnId, job.stage, activeInstruction.value);
      }
      if (job.status === "pending" || job.status === "running") {
        failures = 0;
        const progress = [
          job.status,
          job.stage,
          job.attempt,
          job.updatedAt,
        ].join("/");
        if (progress !== lastProgress) {
          lastProgress = progress;
          lastChange = Date.now();
        }
        if (Date.now() - lastChange >= 90000) {
          pendingJobStatus.value = "进度暂未更新，可取消排程";
        }
        timer = setTimeout(tick, 1200);
        return;
      }
      if (job.status === "succeeded" && job.result?.type === "plan_draft") {
        const generated = await getPlanDraft(job.result.draftId);
        if (!active) return;
        const drafts = await listPlanDrafts().catch(() => openDrafts.value);
        openDrafts.value = drafts.filter(
          (d) =>
            d.status === "draft" &&
            !d.stale &&
            d.basePlanVersionId === (remote.value?.id ?? null),
        );
        if (
          remote.value &&
          (generated.stale || generated.basePlanVersionId !== remote.value.id)
        ) {
          pendingJobId.value = "";
          if (turnId) {
            clearThinkingTimers();
            const turn = findTurn(turnId);
            if (turn) {
              turn.status = "done";
              turn.content = "当前正式计划刚刚发生变化，已为你刷新最新安排。";
              turn.displayedContent = turn.content;
              void persistTurn(turn, activeTurnTargetVersionId.value, {
                content: turn.content,
                status: "done",
              });
            }
          }
          await refresh();
          showToast("当前计划已变化，已为你刷新最新安排", "info");
          return;
        }
        remoteDraft.value = generated;
        switchView(true);
        if (turnId) {
          completeAllTurnStages(turnId, activeInstruction.value);
          const turn = findTurn(turnId);
          if (turn) {
            turn.draftId = generated.draftId;
          }
          const summary = buildAssistantPlanSummary(
            generated,
            courseNameMap.value,
          );
          revealThinkingAndReply(
            turnId,
            generated.thinkingSteps ?? [],
            summary,
          );
        }
        showToast(
          generated.canConfirm
            ? "计划草案已生成，可在左侧日历预览并确认发布"
            : "草案已生成，部分任务存在时间冲突请核对",
          generated.canConfirm ? "success" : "warning",
        );
      } else if (job.status === "failed" || job.status === "cancelled") {
        failedJob.value = job.status === "failed" && job.canRetry ? job : null;
        const rawMsg = `计划生成${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
        const guided = buildSwitchAwareErrorGuidance(rawMsg, {
          chatMode: chatMode.value,
          scopeMode: scopeMode.value,
          hasActivePlan: Boolean(remote.value),
          allCompleted: activePlanAllCompleted.value,
        });
        error.value = rawMsg;
        if (turnId) {
          clearThinkingTimers();
          const turn = findTurn(turnId);
          if (turn) {
            turn.status = "error";
            turn.errorMessage = guided.message;
            turn.canRetry = job.status === "failed" && job.canRetry;
            turn.canRetryFresh = guided.canRetryFresh;
            turn.canSwitchAuto = guided.canSwitchAuto;
            turn.originalPrompt = activeInstruction.value;
            if (turn.startedAt) {
              turn.elapsedSeconds = Math.max(
                0.2,
                (Date.now() - turn.startedAt) / 1000,
              );
            }
            void persistTurn(turn, activeTurnTargetVersionId.value, {
              status: "error",
            });
          }
        }
      }
      clearInFlightPlanJob(sessionUser.value?.id);
      pendingJobId.value = "";
    } catch (cause) {
      if (!active) return;
      const permanent = cause instanceof ApiError && !cause.retryable;
      failures++;
      if (permanent || failures >= 5) {
        if (permanent) clearInFlightPlanJob(sessionUser.value?.id);
        pendingJobId.value = "";
        const msg = permanent
          ? formatError(cause, "无法查询计划任务或读取草案。")
          : "连续五次未能读取进度，后台任务可能仍在运行。请刷新页面恢复查询，无需重复提交。";
        error.value = msg;
        const turnId = activeAssistantTurnId.value;
        if (turnId) {
          clearThinkingTimers();
          const turn = findTurn(turnId);
          if (turn) {
            turn.status = "error";
            turn.errorMessage = msg;
            turn.canRetry = false;
            if (permanent)
              void persistTurn(turn, activeTurnTargetVersionId.value, {
                status: "error",
              });
          }
        }
      } else {
        pendingJobStatus.value = "进度暂不可用，正在重新连接…";
        timer = setTimeout(tick, 3500);
      }
    }
  }
  void tick();
});

// Poll Course QA background jobs routed from the planning chat
watch(pendingQaJobId, (jobId, _, onCleanup) => {
  let active = true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
  });
  if (!jobId || mockEnabled) return;

  async function tickQa() {
    try {
      const job = await getJob(jobId);
      if (!active) return;
      if (job.status === "pending" || job.status === "running") {
        timer = setTimeout(tickQa, 1200);
        return;
      }
      const turnId = activeAssistantTurnId.value;
      if (
        job.status === "succeeded" &&
        job.result?.type === "course_question"
      ) {
        const answer = await getCourseQuestion(job.result.questionId);
        if (!active) return;
        const formatted = formatCourseQuestionReply(answer);
        if (turnId) {
          const turn = findTurn(turnId);
          if (turn) {
            turn.stageHistory = (turn.stageHistory ?? []).map((entry) => ({
              ...entry,
              done: true,
            }));
            turn.sources = formatted.sources;
            turn.intent = "course_question";
          }
          revealThinkingAndReply(turnId, [], formatted.text);
        }
      } else if (job.status === "failed" || job.status === "cancelled") {
        const rawMsg = `资料问答${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
        const guided = buildSwitchAwareErrorGuidance(rawMsg, {
          chatMode: chatMode.value,
          scopeMode: scopeMode.value,
          hasActivePlan: Boolean(remote.value),
          allCompleted: activePlanAllCompleted.value,
        });
        if (turnId) {
          clearThinkingTimers();
          const turn = findTurn(turnId);
          if (turn) {
            turn.status = "error";
            turn.errorMessage = guided.message;
            turn.canRetry = false;
            turn.canSwitchAuto = guided.canSwitchAuto;
            void persistTurn(turn, activeTurnTargetVersionId.value, {
              status: "error",
            });
          }
        }
      }
      clearInFlightPlanJob(sessionUser.value?.id);
      pendingQaJobId.value = "";
    } catch (cause) {
      if (!active) return;
      if (cause instanceof ApiError && !cause.retryable) {
        clearInFlightPlanJob(sessionUser.value?.id);
        pendingQaJobId.value = "";
        const turnId = activeAssistantTurnId.value;
        if (turnId) {
          clearThinkingTimers();
          const turn = findTurn(turnId);
          if (turn) {
            turn.status = "error";
            turn.errorMessage = formatError(cause, "无法获取资料问答结果。");
            turn.canRetry = false;
            void persistTurn(turn, activeTurnTargetVersionId.value, {
              status: "error",
            });
          }
        }
      } else {
        timer = setTimeout(tickQa, 3000);
      }
    }
  }
  void tickQa();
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
    const courseNames = selectedPlanCourses.value.map((c) => c.name);
    const turnId = `ai-${Date.now()}`;
    activeAssistantTurnId.value = turnId;
    activeTurnTargetVersionId.value = activeChatPlanVersionId.value;
    chatTurns.value.push({
      id: turnId,
      role: "assistant",
      createdAt: Date.now(),
      courseNames,
      content: "",
      displayedContent: "",
      status: "thinking",
      startedAt: Date.now(),
      elapsedSeconds: 0.1,
      activeStage: "load_snapshot",
      stageHistory: [
        {
          stage: "load_snapshot",
          ...describePlanningStage(
            "load_snapshot",
            courseNames,
            activeInstruction.value,
          ),
          done: false,
        },
      ],
      thinkingSteps: [],
      thinkingOpen: true,
    });
    startElapsedTicker(turnId);
    setInFlightPlanJob(sessionUser.value?.id, {
      kind: "plan",
      jobId: receipt.jobId,
      turnId,
      targetPlanVersionId: activeTurnTargetVersionId.value,
      instruction: activeInstruction.value,
      courseNames,
      startedAt: Date.now(),
    });
    pendingJobId.value = receipt.jobId;
  } catch (cause) {
    if (cause instanceof ApiError && !cause.retryable) failedJob.value = null;
    error.value = formatError(cause, "重试未成功，请检查计划输入。");
  } finally {
    busy.value = false;
  }
}

async function submitPlanJobForTurn(
  aiTurnId: string,
  instruction: string,
  courseIds: string[],
  chosenName: string,
) {
  const courseNames = selectedPlanCourses.value.map((c) => c.name);
  // The background consent indicator may still be loading or stale.
  // Both plan APIs await a fresh lookup for the exact submitted course scope.
  if (timeBlocked.value) {
    clearThinkingTimers();
    const turn = findTurn(aiTurnId);
    if (turn) {
      turn.intent = "plan";
      turn.suggestedAction = "open_availability";
      turn.stageHistory = (turn.stageHistory ?? []).map((s) => ({
        ...s,
        done: true,
      }));
    }
    const hint = `当前学习时段暂不可用：${timeError.value || timeIssue.value?.message || "请先配置可用学习时段"}。`;
    revealThinkingAndReply(aiTurnId, [], hint);
    return;
  }

  if (!(await checkTime())) {
    clearThinkingTimers();
    revealThinkingAndReply(
      aiTurnId,
      [],
      `当前学习时段未通过校验：${timeError.value || timeIssue.value?.message || "请先配置可用学习时段"}。`,
    );
    return;
  }

  failedJob.value = null;
  const turn = findTurn(aiTurnId);
  if (turn) {
    turn.intent = "plan";
    advanceTurnToStage(aiTurnId, "load_snapshot", instruction);
  }

  const requestOpts = {
    planName: chosenName,
    userInstruction: instruction,
    scopeMode: scopeMode.value,
  };

  const context = recoveryContext.value;
  let receipt: Schema["JobReceipt"];
  try {
    receipt = remote.value
      ? await requestReplan(
          courseIds,
          remote.value.id,
          crypto.randomUUID(),
          requestOpts,
        )
      : await requestInitialPlan(courseIds, crypto.randomUUID(), requestOpts);
  } catch (cause) {
    if (
      !(
        cause instanceof PlanConsentRequired ||
        (cause instanceof ApiError &&
          ["MODEL_CONSENT_REQUIRED", "MODEL_CONSENT_REVOKED"].includes(
            cause.code,
          ))
      )
    )
      throw cause;
    if (
      context !== recoveryContext.value ||
      aiTurnId !== activeAssistantTurnId.value ||
      JSON.stringify([...courseIds].sort()) !==
        JSON.stringify([...planCourseIds.value].sort())
    )
      throw new Error("课程或计划已变化，请重新核对排程范围。", { cause });
    ++consentCheckSeq;
    planConsentReady.value = false;
    consentCheckFailed.value = false;
    consentRecovery.value = {
      aiTurnId,
      instruction,
      courseIds,
      chosenName,
      context,
    };
    clearThinkingTimers();
    if (turn) {
      turn.status = "done";
      turn.thinkingOpen = false;
      turn.content = turn.displayedContent =
        "本次排程需要一份覆盖「" +
        formatPlanCourseNames(courseIds) +
        "」的授权。开启 AI 智能学习服务后即可继续。";
    }
    await nextTick();
    recoveryConsent.value?.open();
    return;
  }
  ++consentCheckSeq;
  planConsentReady.value = true;
  consentCheckFailed.value = false;
  notifyJobSubmitted();
  setInFlightPlanJob(sessionUser.value?.id, {
    kind: "plan",
    jobId: receipt.jobId,
    turnId: aiTurnId,
    targetPlanVersionId: activeTurnTargetVersionId.value,
    instruction,
    courseNames,
    startedAt: turn?.startedAt ?? Date.now(),
  });
  pendingJobId.value = receipt.jobId;
  dialog.value?.close();
}

async function submitCourseQaForTurn(
  aiTurnId: string,
  targetCourseId: string,
  question: string,
) {
  const cname = courseNameMap.value[targetCourseId] ?? "所选课程";
  const qaConsent = await findActiveConsent("course_question", [
    targetCourseId,
  ]);
  const turn = findTurn(aiTurnId);
  if (!qaConsent) {
    clearThinkingTimers();
    if (turn) {
      turn.intent = "course_question";
      turn.originalPrompt = question;
      turn.needsQaConsentCourseId = targetCourseId;
      turn.stageHistory = (turn.stageHistory ?? []).map((s) => ({
        ...s,
        done: true,
      }));
    }
    revealThinkingAndReply(
      aiTurnId,
      [],
      `已识别为「**${cname}**」的课程知识提问。请先开启 AI 智能学习服务，授权后我会立即检索课件原文为你作答。`,
    );
    return;
  }

  if (turn) {
    turn.intent = "course_question";
    turn.originalPrompt = question;
    turn.needsQaConsentCourseId = undefined;
    const info = describePlanningStage("course_qa", [cname], question);
    turn.activeStage = "course_qa";
    turn.stageHistory = [
      ...(turn.stageHistory ?? [])
        .filter((s) => s.stage !== "course_qa")
        .map((s) => ({ ...s, done: true })),
      { stage: "course_qa", ...info, done: false },
    ];
  }

  const receipt = await createCourseQuestion(targetCourseId, {
    question,
    consentId: qaConsent.id,
    idempotencyKey: crypto.randomUUID(),
  });
  notifyJobSubmitted();
  setInFlightPlanJob(sessionUser.value?.id, {
    kind: "qa",
    jobId: receipt.jobId,
    turnId: aiTurnId,
    targetPlanVersionId: activeTurnTargetVersionId.value,
    instruction: question,
    courseNames: [cname],
    startedAt: turn?.startedAt ?? Date.now(),
  });
  pendingQaJobId.value = receipt.jobId;
}

async function handleChatSend(payload: {
  instruction: string;
  forcePlan?: boolean;
  bypassGuard?: boolean;
}) {
  const instruction = payload.instruction.trim();
  if (!instruction || busy.value || pendingJobId.value || pendingQaJobId.value)
    return;
  const courseIds = [...planCourseIds.value];
  const courseNames = selectedPlanCourses.value.map((c) => c.name);
  const chosenName =
    planNameInput.value.trim() ||
    defaultPlanNameForCourses(selectedPlanCourses.value);

  // Mock demo mode: realistic live thinking + streaming demo
  if (mockEnabled) {
    clearAllMockTimers();
    const userTurnId = `user-${Date.now()}`;
    const aiTurnId = `ai-${Date.now() + 1}`;
    activeAssistantTurnId.value = aiTurnId;
    activeInstruction.value = instruction;
    chatTurns.value.push(
      {
        id: userTurnId,
        role: "user",
        createdAt: Date.now(),
        planName: chosenName,
        courseNames: courseNames.length
          ? courseNames
          : ["操作系统", "计算机网络"],
        content: instruction,
      },
      {
        id: aiTurnId,
        role: "assistant",
        createdAt: Date.now(),
        courseNames: courseNames.length
          ? courseNames
          : ["操作系统", "计算机网络"],
        content: "",
        displayedContent: "",
        status: "thinking",
        startedAt: Date.now(),
        elapsedSeconds: 0.1,
        activeStage: "load_snapshot",
        stageHistory: [
          {
            stage: "load_snapshot",
            ...describePlanningStage(
              "load_snapshot",
              courseNames.length ? courseNames : ["操作系统", "计算机网络"],
              instruction,
            ),
            done: false,
          },
        ],
        thinkingSteps: [],
        thinkingOpen: true,
      },
    );
    startElapsedTicker(aiTurnId);
    PLAN_JOB_STAGE_ORDER.slice(1).forEach((stage, i) => {
      mockTimers.push(
        setTimeout(
          () => {
            advanceTurnToStage(aiTurnId, stage, instruction);
          },
          (i + 1) * 390,
        ),
      );
    });
    mockTimers.push(
      setTimeout(() => {
        draft.value = demoDraft();
        showDraft.value = true;
        completeAllTurnStages(aiTurnId, instruction);
        revealThinkingAndReply(
          aiTurnId,
          [
            "优先将核心高频考点安排在上午黄金专注时段，单块控制在 50–60 分钟。",
            "交替编排不同课程模块，避免单一科目长时间疲劳。",
            "保留晚间 10 分钟自选诊断检查掌握变化，所有时段满足每日上限约束。",
          ],
          `已为你生成演示草案「**${chosenName}**」，结合诉求「${instruction}」安排了多色彩语义时间块。\n\n你可以直接在左侧日历查看各颜色模块，或在「预警」面板确认应用草案。`,
        );
      }, 1800),
    );
    return;
  }

  if (loading.value) return;
  if (!courseIds.length) {
    error.value = "请先选择至少一门尚未结束考试的课程。";
    return;
  }

  const directPlan = Boolean(payload.forcePlan) || chatMode.value === "plan";

  busy.value = true;
  error.value = "";
  consentRecovery.value = undefined;
  notice.value = "";

  const userTurnId = `user-${Date.now()}`;
  const aiTurnId = `ai-${Date.now() + 1}`;
  const targetPlanVersionId = activeChatPlanVersionId.value;
  activeAssistantTurnId.value = aiTurnId;
  activeTurnTargetVersionId.value = targetPlanVersionId;
  activeInstruction.value = instruction;

  const firstStage = directPlan ? "load_snapshot" : "route_intent";
  const userTurn: ChatTurn = {
    id: userTurnId,
    role: "user",
    createdAt: Date.now(),
    planName: directPlan ? chosenName : undefined,
    courseNames,
    scopeMode: remote.value ? scopeMode.value : undefined,
    content: instruction,
    transient: true,
  };
  let userPersisted = false;
  const persistUserTurnOnce = () => {
    if (userPersisted) return;
    userPersisted = true;
    userTurn.transient = undefined;
    void persistTurn(userTurn, targetPlanVersionId, { status: "done" });
  };
  chatTurns.value.push(userTurn, {
    id: aiTurnId,
    role: "assistant",
    createdAt: Date.now(),
    courseNames,
    originalPrompt: instruction,
    content: "",
    displayedContent: "",
    status: "thinking",
    startedAt: Date.now(),
    elapsedSeconds: 0.1,
    activeStage: firstStage,
    stageHistory: [
      {
        stage: firstStage,
        ...describePlanningStage(firstStage, courseNames, instruction),
        done: false,
      },
    ],
    thinkingSteps: [],
    thinkingOpen: true,
  });
  startElapsedTicker(aiTurnId);

  try {
    if (directPlan) {
      if (!payload.bypassGuard) {
        const planGuard = evaluatePlanExecutionGuard({
          instruction,
          chatMode: chatMode.value,
          scopeMode: scopeMode.value,
          forcePlan: payload.forcePlan,
          activePlan: remote.value,
          viewingHistory: viewingHistory.value,
          selectedCourseIds: courseIds,
          plannableCourses: plannableCourses.value,
          courseNameMap: courseNameMap.value,
        });
        if (planGuard) {
          clearThinkingTimers();
          const turn = findTurn(aiTurnId);
          if (turn) {
            turn.transient = true;
            turn.guardTitle = planGuard.title;
            turn.guardActions = planGuard.actions;
            turn.stageHistory = [
              {
                stage: "route_intent",
                title: "开关组合预检与防误触保护",
                detail: planGuard.title,
                done: true,
              },
            ];
          }
          revealThinkingAndReply(aiTurnId, [], planGuard.message, {
            persist: false,
          });
          return;
        }
      }
      persistUserTurnOnce();
      await submitPlanJobForTurn(aiTurnId, instruction, courseIds, chosenName);
      return;
    }

    // Route B: Lightweight LLM intent router with automatic deterministic fallback
    const routed = await routePlanChat(
      courseIds,
      instruction,
      Boolean(remote.value),
    );
    const turn = findTurn(aiTurnId);
    if (turn) {
      turn.intent = routed.intent;
      turn.routedBy = routed.routedBy;
      turn.suggestedAction = routed.suggestedAction;
      turn.stageHistory = [
        {
          stage: "route_intent",
          title:
            routed.routedBy === "llm"
              ? "AI 意图理解与智能体调度"
              : "快速意图识别与分流",
          detail: routed.reason,
          done: true,
        },
      ];
    }

    if (chatMode.value === "auto" && routed.intent === "plan") {
      if (!payload.bypassGuard) {
        const planGuard = evaluatePlanExecutionGuard({
          instruction,
          chatMode: chatMode.value,
          scopeMode: scopeMode.value,
          forcePlan: false,
          activePlan: remote.value,
          viewingHistory: viewingHistory.value,
          selectedCourseIds: courseIds,
          plannableCourses: plannableCourses.value,
          courseNameMap: courseNameMap.value,
        });
        if (planGuard) {
          clearThinkingTimers();
          if (turn) {
            turn.transient = true;
            turn.guardTitle = planGuard.title;
            turn.guardActions = planGuard.actions;
          }
          revealThinkingAndReply(aiTurnId, [], planGuard.message, {
            persist: false,
          });
          return;
        }
      }
      persistUserTurnOnce();
      await submitPlanJobForTurn(aiTurnId, instruction, courseIds, chosenName);
      return;
    }

    if (
      routed.intent === "plan_inspect" ||
      routed.intent === "chitchat" ||
      (chatMode.value === "qa" && routed.reply)
    ) {
      persistUserTurnOnce();
      const replyText =
        routed.reply ||
        "已收到你的提问。如需基于这句话生成复习计划，可点击下方按钮或切换至「排程」模式。";
      revealThinkingAndReply(aiTurnId, [], replyText);
      return;
    }

    if (
      chatMode.value === "qa" &&
      routed.intent === "plan" &&
      !payload.bypassGuard
    ) {
      const qaGuard = evaluateQaModeOnPlanGuard();
      clearThinkingTimers();
      if (turn) {
        turn.transient = true;
        turn.guardTitle = qaGuard.title;
        turn.guardActions = qaGuard.actions;
      }
      revealThinkingAndReply(aiTurnId, [], qaGuard.message, {
        persist: false,
      });
      return;
    }

    // Course QA intent (or QA mode fallback for conceptual questions)
    persistUserTurnOnce();
    const targetCourseId = routed.targetCourseId ?? courseIds[0];
    await submitCourseQaForTurn(aiTurnId, targetCourseId, instruction);
  } catch (cause) {
    clearThinkingTimers();
    persistUserTurnOnce();
    const rawMsg = formatError(cause, "处理请求失败，请稍后重试。");
    const guided = buildSwitchAwareErrorGuidance(rawMsg, {
      chatMode: chatMode.value,
      scopeMode: scopeMode.value,
      hasActivePlan: Boolean(remote.value),
      allCompleted: activePlanAllCompleted.value,
    });
    error.value = rawMsg;
    const turn = findTurn(aiTurnId);
    if (turn) {
      turn.status = "error";
      turn.errorMessage = guided.message;
      turn.canRetry = false;
      turn.canRetryFresh = guided.canRetryFresh;
      turn.canSwitchAuto = guided.canSwitchAuto;
      void persistTurn(turn, targetPlanVersionId, { status: "error" });
    }
  } finally {
    busy.value = false;
  }
}

async function handleRetryFresh(instruction: string) {
  scopeMode.value = "fresh";
  if (chatMode.value === "qa") {
    chatMode.value = "auto";
  }
  await handleChatSend({ instruction, forcePlan: true, bypassGuard: true });
}

async function handleRetryAuto(instruction: string) {
  chatMode.value = "auto";
  await handleChatSend({ instruction });
}

async function handleGuardAction(payload: {
  action: SwitchGuardAction;
  prompt: string;
  turnId: string;
}) {
  const { action, prompt, turnId } = payload;
  if (busy.value || pendingJobId.value || pendingQaJobId.value) return;
  // Clean up the transient guard pair before re-sending so conversation stays crisp & deduplicated
  const idx = chatTurns.value.findIndex((item) => item.id === turnId);
  if (idx >= 0) {
    const removeStart =
      idx > 0 &&
      chatTurns.value[idx - 1].role === "user" &&
      chatTurns.value[idx - 1].transient
        ? idx - 1
        : idx;
    chatTurns.value.splice(removeStart, idx - removeStart + 1);
  }
  if (action.kind === "switch_auto") {
    chatMode.value = "auto";
    await handleChatSend({ instruction: prompt });
    return;
  }
  if (action.kind === "switch_fresh_plan") {
    scopeMode.value = "fresh";
    if (chatMode.value === "qa") {
      chatMode.value = "auto";
    }
    await handleChatSend({
      instruction: prompt,
      forcePlan: true,
      bypassGuard: true,
    });
    return;
  }
  if (action.kind === "switch_plan_mode") {
    chatMode.value = "auto";
    await handleChatSend({ instruction: prompt, forcePlan: true });
    return;
  }
  if (
    action.kind === "add_missing_courses" &&
    action.missingCourseIds?.length
  ) {
    const merged = Array.from(
      new Set([...planCourseIds.value, ...action.missingCourseIds]),
    );
    planCourseIds.value = merged;
    await nextTick();
    await handleChatSend({ instruction: prompt, forcePlan: true });
    return;
  }
  if (action.kind === "activate_preview" && action.previewVersionId) {
    await handleActivateVersion(action.previewVersionId);
    await nextTick();
    await handleChatSend({ instruction: prompt, forcePlan: true });
    return;
  }
  if (action.kind === "force_continue_send") {
    await handleChatSend({
      instruction: prompt,
      forcePlan: chatMode.value === "plan",
      bypassGuard: true,
    });
  }
}

async function handleQaConsentGranted(payload: {
  courseId: string;
  question: string;
}) {
  if (busy.value || pendingJobId.value || pendingQaJobId.value) return;
  busy.value = true;
  const aiTurnId = `ai-${Date.now()}`;
  const cname = courseNameMap.value[payload.courseId] ?? "所选课程";
  const targetPlanVersionId = activeChatPlanVersionId.value;
  activeAssistantTurnId.value = aiTurnId;
  activeTurnTargetVersionId.value = targetPlanVersionId;
  chatTurns.value.push({
    id: aiTurnId,
    role: "assistant",
    createdAt: Date.now(),
    courseNames: [cname],
    originalPrompt: payload.question,
    content: "",
    displayedContent: "",
    status: "thinking",
    startedAt: Date.now(),
    elapsedSeconds: 0.1,
    activeStage: "course_qa",
    stageHistory: [],
    thinkingSteps: [],
    thinkingOpen: true,
  });
  startElapsedTicker(aiTurnId);
  try {
    await submitCourseQaForTurn(aiTurnId, payload.courseId, payload.question);
  } catch (cause) {
    clearThinkingTimers();
    const turn = findTurn(aiTurnId);
    if (turn) {
      turn.status = "error";
      turn.errorMessage = formatError(cause, "提交资料问答失败。");
      void persistTurn(turn, targetPlanVersionId, { status: "error" });
    }
  } finally {
    busy.value = false;
  }
}

async function startRemoteDraft(mode: "initial" | "replan") {
  const defaultInstruction =
    mode === "replan"
      ? "结合当前学习进度与考期重新优化复习排程"
      : "根据所选课程考期与当前学情制定复习计划";
  railOpen.value = true;
  railTab.value = "chat";
  await handleChatSend({ instruction: defaultInstruction, forcePlan: true });
}

async function resumeAuthorizedPlan() {
  const request = consentRecovery.value;
  if (
    !request ||
    request.context !== recoveryContext.value ||
    request.aiTurnId !== activeAssistantTurnId.value ||
    busy.value ||
    pendingJobId.value
  )
    return;
  const turn = findTurn(request.aiTurnId);
  if (!turn) return;
  consentRecovery.value = undefined;
  busy.value = true;
  error.value = "";
  turn.status = "thinking";
  turn.startedAt = Date.now();
  turn.content = turn.displayedContent = "";
  startElapsedTicker(turn.id);
  try {
    await submitPlanJobForTurn(
      request.aiTurnId,
      request.instruction,
      request.courseIds,
      request.chosenName,
    );
  } catch (cause) {
    clearThinkingTimers();
    turn.status = "error";
    turn.errorMessage = error.value = formatError(
      cause,
      "提交计划失败，请稍后重试。",
    );
  } finally {
    busy.value = false;
  }
}

function grantAndGenerate() {
  planConsentReady.value = true;
  void startRemoteDraft(remote.value ? "replan" : "initial");
}

function planConsentGranted() {
  consentRecovery.value = undefined;
  planConsentReady.value = true;
  error.value = "";
  showToast("授权已生效，现在可以直接对话生成计划", "success");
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
    showToast(`任务「${task.title}」已重新校验排程`, "success");
  } catch (cause) {
    error.value = formatError(cause, "调整草案任务失败。");
  } finally {
    busy.value = false;
  }
}

async function handleConfirmRemoteDraft(chosenName?: string) {
  if (!remoteDraft.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const finalName =
      chosenName?.trim() ||
      draftPanelName.value.trim() ||
      remoteDraft.value.name?.trim() ||
      undefined;
    const prevActiveId = remote.value?.id ?? null;
    const res = await confirmPlanDraft(
      remoteDraft.value.draftId,
      remoteDraft.value.revision,
      crypto.randomUUID(),
      finalName,
    );
    remote.value = res.plan;
    viewingHistory.value = null;
    creatingFreshThread.value = false;
    remoteDraft.value = null;
    planNameInput.value = "";
    invalidateCachedPlanChat(sessionUser.value?.id, null);
    if (prevActiveId) {
      invalidateCachedPlanChat(sessionUser.value?.id, prevActiveId);
    }
    invalidateCachedPlanChat(sessionUser.value?.id, res.plan.id);
    switchView(false);
    document.getElementById("plan-title")?.scrollIntoView({ block: "start" });
    showToast(`已发布并开始执行「${planDisplayName(res.plan)}」`, "success");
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
    showToast("已放弃草案，当前执行计划保持不变", "info");
    await refresh();
  } catch (cause) {
    error.value = formatError(cause, "放弃草案失败。");
  } finally {
    busy.value = false;
  }
}

async function handleRenameVersion(payload: { id: string; name: string }) {
  if (mockEnabled || busy.value) return;
  const trimmed = payload.name.trim();
  if (!trimmed) return;
  busy.value = true;
  error.value = "";
  try {
    const updated = await renamePlanVersion(payload.id, trimmed);
    if (remote.value?.id === updated.id) {
      remote.value = { ...remote.value, name: updated.name };
    }
    if (viewingHistory.value?.id === updated.id) {
      viewingHistory.value = { ...viewingHistory.value, name: updated.name };
    }
    remoteVersions.value = remoteVersions.value.map((row) =>
      row.id === updated.id ? updated : row,
    );
    editingHeaderName.value = false;
    showToast("方案名称已更新", "success");
  } catch (cause) {
    error.value = formatError(cause, "重命名方案失败。");
  } finally {
    busy.value = false;
  }
}

const canRenameHeader = computed(
  () =>
    !mockEnabled &&
    !viewingHistory.value &&
    (Boolean(remote.value && !showDraft.value) ||
      Boolean(showDraft.value && remoteDraft.value)),
);

async function startHeaderRename() {
  if (!canRenameHeader.value || blocked.value) return;
  if (showDraft.value && remoteDraft.value) {
    headerRenameDraft.value =
      draftPanelName.value.trim() ||
      remoteDraft.value.name?.trim() ||
      defaultPlanNameForCourses(selectedPlanCourses.value);
  } else if (remote.value) {
    headerRenameDraft.value = planDisplayName(remote.value);
  } else {
    return;
  }
  editingHeaderName.value = true;
  await nextTick();
  headerRenameInputRef.value?.focus();
  headerRenameInputRef.value?.select();
}

async function submitHeaderRename() {
  const trimmed = headerRenameDraft.value.trim();
  if (!trimmed) {
    editingHeaderName.value = false;
    return;
  }
  if (showDraft.value && remoteDraft.value) {
    draftPanelName.value = trimmed;
    planNameInput.value = trimmed;
    remoteDraft.value = { ...remoteDraft.value, name: trimmed };
    editingHeaderName.value = false;
    showToast("已更新草案名称，确认执行时将使用该名称", "success");
    return;
  }
  if (!remote.value) return;
  await handleRenameVersion({
    id: remote.value.id,
    name: trimmed,
  });
}

async function handleClearChat() {
  if (pendingJobId.value || pendingQaJobId.value) return;
  const targetId = activeChatPlanVersionId.value;
  clearThinkingTimers();
  clearStreamTimer();
  clearAllMockTimers();
  clearInFlightPlanJob(sessionUser.value?.id);
  chatTurns.value = [];
  activeAssistantTurnId.value = "";
  markThreadCleared(sessionUser.value?.id, targetId);
  if (!mockEnabled) {
    try {
      await clearPlanChatMessages(targetId);
    } catch (cause) {
      error.value = formatError(cause, "清空对话记录失败，请稍后重试。");
    }
  }
}

async function handleActivateVersion(versionId: string) {
  if (mockEnabled || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const res = await activatePlanVersion(versionId, crypto.randomUUID());
    remote.value = res.plan;
    viewingHistory.value = null;
    creatingFreshThread.value = false;
    remoteDraft.value = null;
    switchView(false);
    railOpen.value = true;
    railTab.value = "chat";
    showToast(`已切换至「${planDisplayName(res.plan)}」`, "success");
    await refresh();
  } catch (cause) {
    error.value = formatError(cause, "切换计划方案失败。");
  } finally {
    busy.value = false;
  }
}

async function handleOpenDraftById(draftId: string) {
  if (mockEnabled || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const loaded = await getPlanDraft(draftId);
    remoteDraft.value = loaded;
    switchView(true);
    railOpen.value = true;
    railTab.value = "issues";
  } catch (cause) {
    error.value = formatError(cause, "无法加载计划草案。");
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
      void learningQuiz.value?.open(res.task);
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
    railOpen.value = true;
    railTab.value = "chat";
    return;
  }
  busy.value = true;
  try {
    const result = await getPlanVersion(versionId);
    switchView(false);
    viewingHistory.value = result;
    railOpen.value = true;
    railTab.value = "chat";
  } catch (cause) {
    error.value = formatError(cause, "无法加载方案版本，请重试。");
  } finally {
    busy.value = false;
  }
}

function handleViewActiveFromLibrary() {
  switchView(false);
  railOpen.value = true;
  railTab.value = "chat";
}

function confirm() {
  if (confirmDemoDraft(dailyMinutes.value)) {
    showDraft.value = false;
    showToast("演示草案已应用", "success");
  }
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

// ============================================================
// Rich Task Detail Popover (works in Active, Draft & Preview!)
// ============================================================
const quickDialog = ref<HTMLDialogElement>();
const quickKey = ref("");
const quickTask = computed(() =>
  activeStudyTasks.value.find((t) => t.taskKey === quickKey.value),
);
const quickIsEditable = computed(
  () =>
    !mockEnabled && !showDraft.value && !viewingHistory.value && !!remote.value,
);
const quickPrereqTasks = computed(() => {
  const task = quickTask.value;
  if (!task?.dependencyTaskKeys?.length) return [];
  return task.dependencyTaskKeys.map((depKey) => ({
    taskKey: depKey,
    title:
      activeStudyTasks.value.find((t) => t.taskKey === depKey)?.title ?? depKey,
    done:
      activeStudyTasks.value.find((t) => t.taskKey === depKey)?.status ===
      "completed",
  }));
});
const quickDependentTasks = computed(() => {
  const task = quickTask.value;
  if (!task) return [];
  return activeStudyTasks.value.filter((item) =>
    item.dependencyTaskKeys.includes(task.taskKey),
  );
});

function inspectTask(key: string) {
  pickEvent(key);
  if (mockEnabled) return;
  quickKey.value = key;
  quickDialog.value?.showModal();
}

function jumpToTaskDetail(key: string) {
  const exists = activeStudyTasks.value.some((t) => t.taskKey === key);
  if (!exists) return;
  pickEvent(key);
  quickKey.value = key;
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

function taskKindLabel(kind?: Schema["TaskKind"]): string {
  if (kind === "practice") return "专项练习";
  if (kind === "optional_diagnostic") return "可选诊断";
  return "精读复习";
}

function priorityLabel(priority?: number): string {
  if (!priority) return "常规";
  if (priority <= 1) return "P1 最高优先";
  if (priority === 2) return "P2 高优先";
  if (priority === 3) return "P3 常规";
  return `P${priority} 灵活`;
}

// ============================================================
// Issues & Partial Adjustment Helpers
// ============================================================
const subset = ref<"all" | "overdue" | "today" | "insert">("all");
const insertCourseIds = ref<string[]>([]);
const pointMinutes = ref(20);

const overdueTasks = computed(
  () =>
    remote.value?.tasks.filter((t) => t.status !== "completed" && t.overdue) ??
    [],
);
const overdueTaskCount = computed(() => overdueTasks.value.length);

const problemTasks = computed(
  () =>
    remote.value?.tasks.filter(
      (t) =>
        t.status !== "completed" && t.executionState !== "valid" && !t.overdue,
    ) ?? [],
);

const pendingTaskCount = computed(
  () => visible.value.filter((t) => !t.done).length,
);

const conflictCount = computed(() => {
  const draftConflicts =
    (remoteDraft.value?.conflicts.length ?? 0) +
    (remoteDraft.value?.unscheduledTasks.length ?? 0);
  return draftConflicts + problemTasks.value.length;
});

const totalIssueCount = computed(
  () =>
    overdueTaskCount.value +
    conflictCount.value +
    (timeIssue.value?.blocked ? 1 : 0) +
    (hasDraft.value && !remoteDraft.value?.stale ? 1 : 0),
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

const insertableCourses = computed(() =>
  plannableCourses.value.filter((c) => !remote.value?.courseIds.includes(c.id)),
);

const subsetOptions = computed(() => [
  { value: "all", label: "前往 AI 对话重新规划" },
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

async function runPartialPreview(scope: "overdue" | "today" | "insert") {
  const plan = remote.value;
  if (!plan || blocked.value) return;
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
    const generated = await createManualAdjustmentDraft(
      ids,
      plan.id,
      crypto.randomUUID(),
      {
        adjustmentScope: scope,
        ...(scope === "insert" ? { minutesPerPoint: pointMinutes.value } : {}),
        planName: plan.name ?? undefined,
      },
    );
    remoteDraft.value = generated;
    switchView(true);
    railOpen.value = true;
    railTab.value = "issues";
    showToast("已生成局部调整草案，请核对变更后确认发布", "info");
    await nextTick();
    showDecision();
  } catch (e) {
    error.value = formatError(e, "无法生成局部调整草案。");
  } finally {
    busy.value = false;
  }
}

async function partialPreview() {
  if (subset.value === "all" || partialScopeEmpty.value) return;
  await runPartialPreview(subset.value);
}

async function handleQuickOverdueReplan() {
  if (!overdueTaskCount.value) return;
  await runPartialPreview("overdue");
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
    { label: "调整时间", count: rescheduled },
    { label: "新增", count: added },
    { label: "已完成", count: completed },
  ];
  if (updated) items.push({ label: "更新", count: updated });
  if (removed) items.push({ label: "移除", count: removed });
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
  manual_adjustment: "手动改期 / 切换",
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

const currentHeadingTitle = computed(() => {
  if (viewingHistory.value) return planDisplayName(viewingHistory.value);
  if (showDraft.value && remoteDraft.value) {
    return remoteDraft.value.name?.trim() || "待确认计划草案";
  }
  if (remote.value) return planDisplayName(remote.value);
  return "复习计划";
});

const planStatus = computed(() => {
  if (loading.value) return "加载中";
  if (pendingJobId.value) return pendingJobStatus.value || "排程中";
  if (needsUpdate.value) return "需要更新";
  if (showDraft.value) return "草案待确认";
  if (viewingHistory.value)
    return `参考预览 V${viewingHistory.value.versionNumber}`;
  if (remote.value) return `执行中 V${remote.value.versionNumber}`;
  if (mockEnabled && version.value) return `执行中 V${version.value}`;
  return hasDraft.value ? "草案待确认" : "尚未生成";
});

const draftSummary = computed(() => {
  const current = remoteDraft.value;
  if (!current || !showDraft.value) return "";
  if (current.canConfirm)
    return `正在预览「${current.name?.trim() || "新计划草案"}」，确认后将生效`;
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
  <section class="plan-page" aria-labelledby="plan-title">
    <LearningQuiz ref="learningQuiz" @view-plan="quickDialog?.close()" />
    <header class="ep-page-head planner-head">
      <div class="ep-row plan-title-row">
        <form
          v-if="editingHeaderName"
          class="header-rename-form"
          @submit.prevent="submitHeaderRename"
        >
          <input
            ref="headerRenameInputRef"
            v-model="headerRenameDraft"
            type="text"
            maxlength="120"
            class="ep-control header-rename-input"
            aria-label="修改当前计划名称"
            required
            @keydown.esc.prevent="editingHeaderName = false"
          />
          <button type="submit" class="ep-btn-sm primary" :disabled="busy">
            <Check class="ep-icon" aria-hidden="true" />保存
          </button>
          <button
            type="button"
            class="ep-btn-sm"
            @click="editingHeaderName = false"
          >
            取消
          </button>
        </form>
        <h1
          v-else
          id="plan-title"
          :class="{ 'plan-title-editable': canRenameHeader }"
          :title="canRenameHeader ? '双击可修改方案名称' : undefined"
          @dblclick="startHeaderRename"
        >
          {{ currentHeadingTitle }}
        </h1>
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
          v-if="remote && !viewingHistory"
          :disabled="blocked"
          aria-haspopup="dialog"
          @click="openPanel('manual')"
        >
          <Calendar class="ep-icon" />手动改期
        </button>
        <button
          v-if="!mockEnabled"
          :disabled="blocked"
          aria-haspopup="dialog"
          @click="openPanel('settings')"
        >
          <Setting class="ep-icon" />计划设置
        </button>
      </div>
    </header>

    <!-- Rich Task Detail Popover -->
    <dialog
      ref="quickDialog"
      class="ep-dialog task-popover"
      :class="{
        'task-popover-wide': Boolean(
          remote &&
            !showDraft &&
            !viewingHistory &&
            quickTask &&
            quickTask.kind !== 'optional_diagnostic',
        ),
      }"
      aria-label="任务详情"
      @close="quickKey = ''"
      @click.self="quickDialog?.close()"
    >
      <div v-if="quickTask" class="ep-fields">
        <header class="ep-card-head">
          <div class="popover-title-wrap">
            <h3>{{ quickTask.title }}</h3>
            <div class="popover-badges">
              <span class="ep-badge">
                {{ courseNameMap[quickTask.courseId] ?? "课程" }}
              </span>
              <span
                class="ep-badge"
                :data-tone="
                  quickTask.kind === 'practice' ? 'indigo' : undefined
                "
              >
                {{ taskKindLabel(quickTask.kind) }}
              </span>
              <span class="ep-badge">{{
                priorityLabel(quickTask.priority)
              }}</span>
              <span
                class="ep-badge"
                :data-state="
                  quickTask.status === 'completed' ? 'ready' : undefined
                "
              >
                {{ taskStatusLabels[quickTask.status] }}
              </span>
            </div>
          </div>
          <button type="button" @click="quickDialog?.close()">关闭</button>
        </header>

        <p class="popover-time">
          <Clock class="ep-icon" aria-hidden="true" />
          {{ shanghaiDateFormat.format(new Date(quickTask.startAt)) }} ·
          {{ clock(quickTask.startAt) }} – {{ clock(quickTask.endAt) }} ·
          {{ quickTask.estimatedMinutes }} 分钟 ·
          {{ quickTask.required ? "必做任务" : "可选任务" }}
        </p>

        <div v-if="quickTask.reason" class="popover-reason-box">
          <span class="popover-reason-kicker">
            <MagicStick class="ep-icon" aria-hidden="true" />AI 规划理由
          </span>
          <p>{{ quickTask.reason }}</p>
        </div>

        <div
          v-if="quickPrereqTasks.length || quickDependentTasks.length"
          class="popover-deps"
        >
          <div v-if="quickPrereqTasks.length" class="dep-group">
            <small>前置先修任务</small>
            <div class="dep-chips">
              <button
                v-for="dep in quickPrereqTasks"
                :key="dep.taskKey"
                type="button"
                class="dep-chip"
                :data-done="dep.done"
                @click="jumpToTaskDetail(dep.taskKey)"
              >
                {{ dep.done ? "✓ " : "→ " }}{{ dep.title }}
              </button>
            </div>
          </div>
          <div v-if="quickDependentTasks.length" class="dep-group">
            <small>完成后解锁</small>
            <div class="dep-chips">
              <button
                v-for="dep in quickDependentTasks"
                :key="dep.taskKey"
                type="button"
                class="dep-chip"
                @click="jumpToTaskDetail(dep.taskKey)"
              >
                {{ dep.title }}
              </button>
            </div>
          </div>
        </div>

        <p v-if="quickTask.executionState !== 'valid'" class="task-issue">
          <span class="ep-badge" :data-tone="taskBadgeTone(quickTask)">{{
            taskLabel(quickTask)
          }}</span>
          {{ formatTaskReasons(quickTask.executionReasons) }}
        </p>

        <TaskOverview
          v-if="
            remote &&
            !showDraft &&
            !viewingHistory &&
            quickTask.kind !== 'optional_diagnostic'
          "
          :task="quickTask"
          :plan="remote.id"
        />

        <div class="ep-actions">
          <button
            v-if="
              quickIsEditable &&
              quickTask.kind === 'practice' &&
              quickTask.status !== 'completed' &&
              canStudy(quickTask)
            "
            class="primary"
            @click="learningQuiz?.open(quickTask)"
          >
            开始定向练习
          </button>
          <RouterLink
            v-else-if="quickTask.kind === 'practice'"
            :to="{
              path: '/assessment',
              query: { course: quickTask.courseId, kind: 'retest' },
            }"
            class="ep-button primary"
            @click="quickDialog?.close()"
            >去定向练习</RouterLink
          >
          <RouterLink
            v-else-if="quickTask.kind === 'optional_diagnostic'"
            :to="{ path: '/assessment', query: { course: quickTask.courseId } }"
            class="ep-button primary"
            @click="quickDialog?.close()"
            >前往诊断测评</RouterLink
          >
          <RouterLink
            v-if="taskReading(quickTask) && (showDraft || viewingHistory)"
            :to="taskReading(quickTask)!"
            class="ep-button"
            :class="{ primary: quickTask.kind === 'review' }"
            @click="quickDialog?.close()"
            >打开复习资料</RouterLink
          >
          <template v-if="quickIsEditable">
            <template v-if="quickTask.status !== 'completed'">
              <button
                v-if="canStudy(quickTask)"
                type="button"
                :disabled="busy"
                @click="
                  quickDialog?.close();
                  handleRemoteTaskProgress(quickTask, 'completed');
                "
              >
                {{ quickTask.overdue ? "补记完成" : "标为完成" }}
              </button>
              <button
                type="button"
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
                type="button"
                :disabled="blocked"
                @click="
                  quickMove(
                    quickTask.taskKey,
                    new Date(
                      shanghaiDateFormat.format(
                        new Date(Date.now() + 86400000),
                      ) +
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
              <button
                type="button"
                :disabled="blocked"
                @click="quickMove(quickTask.taskKey)"
              >
                调整时间
              </button>
            </template>
            <button
              v-else-if="quickTask.undoCompletion"
              type="button"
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
          </template>
        </div>
      </div>
    </dialog>

    <!-- Settings / Manual Move / Partial Adjustment Dialog -->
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
            <strong>● {{ planDisplayName(remote) }}（当前生效）</strong
            ><small>{{
              shanghaiDateFormat.format(new Date(remote.confirmedAt))
            }}</small>
          </div>
        </button>
        <div v-for="row in historyRows" :key="row.id" class="version-entry">
          <div>
            <strong>{{ planDisplayName(row) }}</strong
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
                v-model="moveDay"
                type="date"
                :min="shanghaiDateFormat.format(new Date())"
                required
                :disabled="busy"
            /></label>
            <label
              >开始时间<input
                v-model="moveTime"
                type="time"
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
          <button type="button" :disabled="busy" @click="dismiss">取消</button>
          <button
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
            <label v-for="course in insertableCourses" :key="course.id"
              ><input
                v-model="insertCourseIds"
                type="checkbox"
                :value="course.id"
              />{{ course.name }}</label
            >
            <p v-if="!insertableCourses.length" class="ep-muted">
              当前没有尚未考完的新课程可插入。
            </p>
            <label
              >每个可复习知识点安排一项必做任务，时长（分钟）<input
                v-model.number="pointMinutes"
                type="number"
                min="5"
                max="120"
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
            <legend>
              选择尚未结束考试的课程 · 已选 {{ selectedPlanCourses.length }} 门
            </legend>
            <label v-for="course in plannableCourses" :key="course.id">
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
                  : ""
              }}</small>
            </label>
            <p v-if="!plannableCourses.length" class="ep-muted">
              暂无未来考期的课程。
              <RouterLink to="/courses">前往我的课程</RouterLink>
            </p>
            <small
              v-if="expiredCourses.length || unscheduledCourses.length"
              class="ep-muted"
            >
              已自动排除 {{ expiredCourses.length }} 门考试已结束课程与
              {{ unscheduledCourses.length }} 门未设考期课程。
            </small>
            <small v-if="plannableCourses.length && !planCourseIds.length"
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
            <div v-else-if="selectedPlanCourses.length" class="ep-row">
              <span
                class="ep-badge"
                :data-state="planConsentReady ? 'ready' : 'pending'"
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
                v-if="planConsentReady === false && panel === 'planning'"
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
                class="ep-btn-sm tone-amber"
                purpose="plan_generation"
                :courses="selectedPlanCourses"
                @proceed="grantAndGenerate"
                @granted="planConsentGranted"
              >
                开启 AI 智能学习服务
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

          <div v-if="availability && !timeIssue" class="time-summary">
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
            v-if="remote && panel === 'settings'"
            class="settings-scope-mode"
          >
            <span class="settings-scope-label">新对话规划方式</span>
            <div class="ep-tabs" role="group" aria-label="规划方式">
              <button
                type="button"
                :aria-pressed="scopeMode === 'continue'"
                :disabled="busy"
                @click="scopeMode = 'continue'"
              >
                延续当前重规划
              </button>
              <button
                type="button"
                :aria-pressed="scopeMode === 'fresh'"
                :disabled="busy"
                @click="scopeMode = 'fresh'"
              >
                新建独立方案
              </button>
            </div>
            <small class="ep-muted">
              {{
                scopeMode === "fresh"
                  ? "按所选课程独立生成新方案，确认后可随时在「方案」库切回原计划。"
                  : "保留当前未完成任务与已完成进度，在此基础上优化排程。"
              }}
            </small>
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

          <p class="ep-muted">
            课程选择同步到右侧 AI 规划对话。学习时间和授权分别保存。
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
              {{ busy ? "正在提交…" : "在对话中生成草案" }}
            </button>
          </footer>
        </template>
      </section>
      <p v-if="error" role="alert" class="ep-error">{{ error }}</p>
    </dialog>

    <!-- Status / Error / Banners -->
    <div v-if="viewingHistory" class="ep-banner ep-card-head preview-banner">
      <div>
        <strong>正在参考预览「{{ planDisplayName(viewingHistory) }}」</strong>
        <small class="ep-muted"
          >当前执行的计划不受影响，你可随时切换为执行方案。</small
        >
      </div>
      <div class="ep-actions">
        <button
          type="button"
          class="ep-btn-sm tone-teal"
          :disabled="blocked"
          @click="handleActivateVersion(viewingHistory.id)"
        >
          <VideoPlay class="ep-icon" aria-hidden="true" />切换为当前执行
        </button>
        <button type="button" class="ep-btn-sm" @click="switchView(false)">
          返回当前计划
        </button>
      </div>
    </div>

    <section
      v-if="needsUpdate"
      class="ep-banner plan-pending update-notice"
      aria-labelledby="update-heading"
    >
      <Clock class="ep-icon" aria-hidden="true" />
      <div>
        <h2 id="update-heading">复习计划草案需要更新</h2>
        <p>你的学习信息已发生变化，请在右侧 AI 对话中重新生成最新安排。</p>
      </div>
      <button
        type="button"
        class="primary"
        :disabled="busy || loading || !!pendingJobId"
        @click="selectRailTab('chat')"
      >
        <Refresh class="ep-icon" aria-hidden="true" />重新对话生成
      </button>
    </section>

    <p v-if="loading" role="status" class="ep-muted">正在查看当前计划…</p>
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

    <div v-if="consentRecovery" class="ep-banner plan-consent-recovery">
      <div>
        <strong>当前授权不覆盖所选课程范围。</strong>
        <p>请核对所选课程并补充计划生成授权。</p>
      </div>
      <ConsentAction
        ref="recoveryConsent"
        class="tone-amber"
        purpose="plan_generation"
        :courses="selectedPlanCourses"
        :request-key="consentRecovery.aiTurnId"
        action="生成计划"
        @proceed="resumeAuthorizedPlan"
        @granted="planConsentGranted"
      >
        开启 AI 智能学习服务
      </ConsentAction>
    </div>

    <!-- Reclaim.ai 3-Track Workspace: Wide Calendar | Right Copilot Drawer | Far-Right Icon Rail -->
    <div class="plan-reclaim-shell" :class="{ 'rail-collapsed': !railOpen }">
      <!-- Left Wide Calendar Pane -->
      <div class="plan-main-col">
        <article class="ep-card plan-calendar">
          <nav class="plan-card-topbar" aria-label="计划视图">
            <div class="plan-tabs">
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
                待确认草案 <span>{{ openDrafts.length || 1 }}</span>
              </button>
            </div>
            <button
              v-if="!mockEnabled"
              type="button"
              class="plan-tabs-right"
              @click="selectRailTab('plans')"
            >
              <FolderOpened class="ep-icon" aria-hidden="true" />方案库（{{
                remoteVersions.length
              }}）
            </button>
          </nav>

          <div
            v-if="hasDraft && showDraft && !needsUpdate"
            class="ep-banner ep-card-head plan-pending"
          >
            <div class="ep-row">
              <Warning class="ep-icon" aria-hidden="true" />
              <strong>{{ draftSummary || "正在预览计划草案" }}</strong>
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
            <div class="ep-actions">
              <button
                v-if="remoteDraft?.canConfirm"
                type="button"
                class="primary ep-btn-sm"
                :disabled="blocked"
                @click="handleConfirmRemoteDraft()"
              >
                确认执行
              </button>
              <button type="button" class="ep-btn-sm" @click="showDecision">
                核对与微调 →
              </button>
            </div>
          </div>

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

          <!-- Single-Line Reclaim Semantic Legend + Courses + Hide Completed -->
          <div class="legend" aria-label="时间块语义图例">
            <span class="sem-chip sem-focus"><i />专注精读</span>
            <span class="sem-chip sem-review"><i />常规复习</span>
            <span class="sem-chip sem-practice"><i />专项练习</span>
            <span class="sem-chip sem-diagnostic"><i />可选诊断</span>
            <span class="sem-chip sem-conflict"><i />冲突/逾期</span>
            <span class="sem-chip sem-completed"><i />已完成历史</span>
            <span
              v-if="exams.length"
              class="exam-legend"
              title="考试按课程考试时间起算，固定展示一小时，不计入复习时长"
              >★ 考试</span
            >
            <span v-if="legend.length" class="legend-sep" aria-hidden="true" />
            <span
              v-for="course in legend"
              :key="course.id"
              class="course-chip-dot"
              :class="colorClass(course.id)"
              ><i />{{ course.name }}</span
            >
            <button
              class="legend-toggle"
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
                  :aria-label="
                    event.title +
                    ' · ' +
                    event.extendedProps.hours +
                    ' · ' +
                    event.extendedProps.course
                  "
                  type="button"
                  :title="
                    event.title +
                    ' · ' +
                    event.extendedProps.hours +
                    (event.extendedProps.course
                      ? ' · ' + event.extendedProps.course
                      : '') +
                    (event.extendedProps.reason
                      ? '\n理由：' + event.extendedProps.reason
                      : '')
                  "
                  @click="inspectTask(event.id)"
                >
                  <span class="event-title-line">
                    <i class="event-course-dot" aria-hidden="true" />
                    <strong>{{
                      event.extendedProps.durationMin < 45 &&
                      viewType !== "dayGridMonth"
                        ? event.title.replace(/^(?:间隔巩固[：:]|↻)\s*/, "")
                        : event.title
                    }}</strong>
                    <span
                      v-if="event.extendedProps.done"
                      class="event-check"
                      aria-hidden="true"
                      >✓</span
                    >
                  </span>
                  <small
                    v-if="
                      event.extendedProps.durationMin < 45 &&
                      viewType !== 'dayGridMonth'
                    "
                    class="short-task-hours"
                    >{{ event.extendedProps.hours }}</small
                  >
                  <small
                    v-else-if="
                      multipleCoursesInView &&
                      event.extendedProps.course &&
                      event.extendedProps.durationMin >= 45
                    "
                    class="event-sub-meta"
                  >
                    {{ event.extendedProps.course }} ·
                    {{ event.extendedProps.hours }}
                  </small>
                </button>
              </template>
            </FullCalendar>
          </div>

          <p v-if="!visible.length && !loading" class="ep-empty">
            {{
              !needsUpdate && showDraft && remoteDraft?.unscheduledTasks.length
                ? "草案中没有任务排入日历，请查看右侧「预警」面板的未排入原因。"
                : "还没有排定复习任务，请在右侧「AI 对话」选择课程并说出你的备考节奏。"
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
                remote?.tasks.some(
                  (t) => t.executionState === 'needs_adjustment',
                )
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
                {{
                  remote.tasks.filter((t) => t.status !== "completed").length
                }}
              </button>
              <button
                type="button"
                :aria-pressed="taskListFilter === 'completed'"
                @click="taskListFilter = 'completed'"
              >
                已完成
                {{
                  remote.tasks.filter((t) => t.status === "completed").length
                }}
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
                <div class="task-record-main">
                  <span>
                    {{ task.title }} · {{ taskKindLabel(task.kind) }} ·
                    {{ task.required ? "必做" : "可选" }} ·
                    {{ taskStatusLabels[task.status] ?? task.status }}（剩余
                    {{ task.remainingMinutes }} 分钟）
                  </span>
                  <small v-if="task.reason" class="ep-muted task-record-reason">
                    规划理由：{{ task.reason }}
                  </small>
                </div>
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
                  v-if="task.kind === 'practice'"
                  class="ep-button ep-btn-sm"
                  :to="{
                    path: '/assessment',
                    query: { course: task.courseId, kind: 'retest' },
                  }"
                  >定向练习</RouterLink
                >
                <button
                  v-if="
                    !showDraft &&
                    !viewingHistory &&
                    task.kind !== 'optional_diagnostic'
                  "
                  type="button"
                  class="ep-btn-sm"
                  @click="inspectTask(task.taskKey)"
                >
                  查看复习资料
                </button>
                <RouterLink
                  v-if="(showDraft || viewingHistory) && taskReading(task)"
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
                  >{{ item.title }} ·
                  {{ item.required ? "必做" : "可选" }}</span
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
      </div>

      <!-- Right Persistent Copilot / Issues / Tasks / Plans Drawer -->
      <aside
        v-show="railOpen"
        class="plan-copilot-drawer"
        aria-label="右侧智能规划工作栏"
      >
        <!-- Tab 1: AI Copilot Chat -->
        <PlanCopilotChat
          v-show="railTab === 'chat'"
          :plannable-courses="plannableCourses"
          :expired-courses="expiredCourses"
          :unscheduled-courses="unscheduledCourses"
          :selected-course-ids="planCourseIds"
          :plan-name="planNameInput"
          :chat-mode="chatMode"
          :scope-mode="scopeMode"
          :has-active-plan="Boolean(remote)"
          :active-plan="remote"
          :remote-draft="remoteDraft"
          :active-draft-selected="showDraft"
          :availability="availability"
          :time-issue="timeIssue"
          :time-error="timeError"
          :checking-time="checkingTime"
          :plan-consent-ready="planConsentReady"
          :consent-check-failed="consentCheckFailed"
          :alternative-plan-consent="alternativePlanConsent"
          :availability-link="availabilityLink"
          :turns="chatTurns"
          :busy="busy"
          :pending-job-id="pendingJobId || pendingQaJobId"
          :plan-progress="pendingJobId ? pendingJobStatus : ''"
          :cancelling-plan="cancellingPlan"
          @cancel-plan="cancelPlan"
          :overdue-count="overdueTaskCount"
          :conflict-count="conflictCount"
          :weekly-available-hours="weeklyAvailableHours"
          :mock-enabled="mockEnabled"
          :active-thread-label="activeThreadLabel"
          :loading-history="chatHistoryLoading"
          :switch-risk="switchRisk"
          :active-plan-all-completed="activePlanAllCompleted"
          @update:plan-name="planNameInput = $event"
          @update:chat-mode="chatMode = $event"
          @update:scope-mode="scopeMode = $event"
          @send="handleChatSend"
          @skip-stream="handleSkipStream"
          @toggle-thinking="handleToggleThinking"
          @retry-job="retryPlanJob"
          @retry-fresh="handleRetryFresh"
          @retry-auto="handleRetryAuto"
          @guard-action="handleGuardAction"
          @qa-consent-granted="handleQaConsentGranted"
          @check-time="checkTime"
          @check-consent="checkPlanConsent(planCourseIds)"
          @apply-consent-scope="applyPlanConsentScope"
          @consent-granted="planConsentGranted"
          @preview-draft="switchView(true)"
          @confirm-draft="handleConfirmRemoteDraft"
          @reject-draft="handleRejectRemoteDraft"
          @open-issues="selectRailTab('issues')"
          @open-settings="openPanel('settings')"
          @clear-chat="handleClearChat"
          @quick-overdue-replan="handleQuickOverdueReplan"
        >
          <template #review>
            <div
              v-if="suggestion && !showDraft && !viewingHistory"
              class="review-suggestion"
            >
              <div class="ep-card-head">
                <b>间隔复习建议</b
                ><span class="ep-badge"
                  >答对 {{ suggestion.correct }} / {{ suggestion.total }}</span
                >
              </div>
              <p>
                「{{ suggestion.title }}」{{
                  suggestion.task
                    ? "原定 " + dateLabel(Date.parse(suggestion.task.startAt))
                    : "暂无后续任务"
                }}，建议{{
                  dateLabel(suggestion.due)
                }}巩固。实际时间以草案为准。
              </p>
              <RouterLink
                v-if="suggestion.paper"
                :to="resultLink(suggestion.course, suggestion.paper)"
                >查看答卷与解析 →</RouterLink
              >
              <div class="ep-actions">
                <button
                  class="primary ep-btn-sm"
                  :disabled="busy"
                  @click="previewReview(suggestion)"
                >
                  {{
                    suggestion.task ? "预览调整" : "延续重排并补充巩固"
                  }}</button
                ><button class="ep-btn-sm" @click="ignoreReview(suggestion)">
                  保持原计划
                </button>
              </div>
            </div></template
          ></PlanCopilotChat
        >

        <!-- Tab 2: Issues & Draft Decision / Fine-tuning -->
        <section
          v-show="railTab === 'issues'"
          class="side-panel"
          aria-label="排程预警与草案核对"
        >
          <header class="side-panel-head">
            <div>
              <h2>排程预警与草案核对</h2>
              <small class="ep-muted"
                >冲突诊断、逾期顺延、草案微调与发布确认</small
              >
            </div>
            <button
              v-if="remote"
              type="button"
              class="ep-btn-sm"
              :disabled="blocked"
              @click="openPanel('planning')"
            >
              局部重排
            </button>
          </header>

          <div class="side-panel-body">
            <!-- Remote Draft Confirmation & Fine-Tuning -->
            <article
              v-if="!mockEnabled && remoteDraft && !needsUpdate"
              id="draft-decision"
              class="plan-draft-box ep-fields"
            >
              <div class="ep-card-head">
                <strong>{{
                  remoteDraft.name?.trim() || "待确认计划草案"
                }}</strong>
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
              <dl class="plan-draft-meta">
                <dt>规划方式</dt>
                <dd>
                  {{ draftModeLabels[remoteDraft.mode] ?? remoteDraft.mode }}
                </dd>
              </dl>

              <label class="draft-rename-field">
                <span>确认后的方案名称</span>
                <input
                  v-model="draftPanelName"
                  type="text"
                  maxlength="120"
                  class="ep-control"
                  placeholder="输入方案名称"
                  :disabled="busy"
                />
              </label>

              <form
                v-if="editableTasks.length && !remoteDraft.stale"
                class="ep-fields"
                @submit.prevent="adjustRemoteTask"
              >
                <label
                  >微调草案任务时间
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
                <div class="ep-actions">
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
                    class="ep-btn-sm"
                    :disabled="busy || !editTaskKey || !editDay || !editTime"
                  >
                    校验改期
                  </button>
                </div>
              </form>

              <div
                v-if="
                  remoteDraft.conflicts.length ||
                  remoteDraft.unscheduledTasks.length
                "
                class="issue-conflict-box"
              >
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
                  <strong
                    >未排入任务（{{
                      remoteDraft.unscheduledTasks.length
                    }}）：</strong
                  >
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
              </div>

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
                    {{ row.label }} <strong>{{ row.count }}</strong>
                  </span>
                </div>
                <details v-if="changedDiffRows.length">
                  <summary>
                    查看变更明细（{{ changedDiffRows.length }} 项）
                  </summary>
                  <ul class="ep-list diff-detail-list">
                    <li v-for="diff in changedDiffRows" :key="diff.taskKey">
                      <strong>{{ draftTaskTitle(diff.taskKey) }}</strong> ·
                      {{ diffChangeLabels[diff.change] ?? diff.change }} ·
                      {{ diff.reason }}
                    </li>
                  </ul>
                </details>
              </div>

              <p v-if="!canPublish && !busy" class="ep-muted">
                请先调整学习时间或任务安排，再确认发布。
              </p>
              <div class="plan-draft-actions">
                <button
                  class="primary"
                  type="button"
                  :disabled="
                    blocked || !remoteDraft.canConfirm || remoteDraft.stale
                  "
                  @click="handleConfirmRemoteDraft(draftPanelName)"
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
            </article>

            <!-- Mock Draft Controls -->
            <article
              v-if="mockEnabled && draft"
              id="draft-decision"
              class="plan-draft-box ep-fields"
            >
              <div class="ep-card-head">
                <strong>草案参数校验</strong>
                <span class="ep-badge">本地演示</span>
              </div>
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
            </article>

            <!-- Overdue Tasks Alert Card -->
            <article v-if="overdueTasks.length" class="issue-reclaim-card">
              <div class="issue-card-top">
                <span class="issue-pill-danger"
                  >逾期任务 · {{ overdueTasks.length }} 项</span
                >
                <button
                  type="button"
                  class="ep-btn-sm tone-teal"
                  :disabled="blocked"
                  @click="handleQuickOverdueReplan"
                >
                  一键重排逾期
                </button>
              </div>
              <ul class="issue-task-list">
                <li v-for="task in overdueTasks" :key="task.taskKey">
                  <div>
                    <strong>{{ task.title }}</strong>
                    <small class="ep-muted"
                      >{{ shanghaiDateFormat.format(new Date(task.startAt)) }}
                      {{ clock(task.startAt) }}–{{ clock(task.endAt) }}</small
                    >
                  </div>
                  <div class="ep-actions">
                    <button
                      type="button"
                      class="ep-btn-sm"
                      :disabled="blocked"
                      @click="quickMove(task.taskKey)"
                    >
                      改期
                    </button>
                    <button
                      v-if="canStudy(task)"
                      type="button"
                      class="ep-btn-sm tone-teal"
                      :disabled="busy"
                      @click="handleRemoteTaskProgress(task, 'completed')"
                    >
                      补记完成
                    </button>
                  </div>
                </li>
              </ul>
            </article>

            <!-- Conflict / Unavailable Tasks -->
            <article v-if="problemTasks.length" class="issue-reclaim-card">
              <div class="issue-card-top">
                <span class="issue-pill-warn"
                  >状态受阻 · {{ problemTasks.length }} 项</span
                >
              </div>
              <ul class="issue-task-list">
                <li v-for="task in problemTasks" :key="task.taskKey">
                  <div>
                    <strong>{{ task.title }}</strong>
                    <small class="ep-muted">{{
                      formatTaskReasons(task.executionReasons)
                    }}</small>
                  </div>
                  <button
                    type="button"
                    class="ep-btn-sm"
                    @click="inspectTask(task.taskKey)"
                  >
                    详情
                  </button>
                </li>
              </ul>
            </article>

            <!-- Availability Warning -->
            <article v-if="timeIssue?.blocked" class="issue-reclaim-card">
              <div class="issue-card-top">
                <span class="issue-pill-warn">学习时段提醒</span>
              </div>
              <p class="issue-desc">{{ timeIssue.message }}</p>
              <RouterLink
                class="ep-button ep-btn-sm tone-teal"
                :to="
                  timeIssue.target === '/courses'
                    ? '/courses'
                    : availabilityLink
                "
              >
                {{
                  timeIssue.target === "/courses"
                    ? "前往设置考期"
                    : "前往配置时段"
                }}
              </RouterLink>
            </article>

            <div
              v-if="
                !remoteDraft &&
                !(mockEnabled && draft) &&
                !overdueTasks.length &&
                !problemTasks.length &&
                !timeIssue?.blocked
              "
              class="issue-all-clear"
            >
              <Check class="ep-icon clear-icon" aria-hidden="true" />
              <strong>排程状态健康</strong>
              <p class="ep-muted">
                当前没有逾期、冲突或待确认草案，可按日历稳步推进。
              </p>
            </div>
          </div>
        </section>

        <!-- Tab 3: Tasks Progress & Selected Day Agenda -->
        <section
          v-show="railTab === 'tasks'"
          class="side-panel"
          aria-label="进度与当日任务"
        >
          <header class="side-panel-head">
            <div>
              <h2>{{ showDraft ? "草案概览" : periodName + "进度" }}</h2>
              <small class="ep-muted">{{ dayLabel }} 议程与执行状态</small>
            </div>
            <button
              v-if="visible.length"
              type="button"
              class="ep-btn-sm"
              @click="showRecords"
            >
              全部列表
            </button>
          </header>

          <div class="side-panel-body">
            <div class="plan-week-box">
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
                      weekSummary.percent === null
                        ? "—"
                        : weekSummary.percent + "%"
                    }}</strong>
                  </div>
                </div>
                <div>
                  <small>必做已完成</small
                  ><b
                    >{{ weekSummary.finished }} / {{ weekSummary.required }}</b
                  >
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
            </div>

            <div class="agenda-section">
              <header class="agenda-head">
                <h3>{{ isToday ? "今日" : "当日" }}任务</h3>
                <small class="ep-muted">{{ dayLabel }}</small>
              </header>
              <p v-if="!agendaGroups.length" class="ep-muted">
                {{
                  loading
                    ? "正在加载…"
                    : !showCompletedHistory && dailyHistory.length
                      ? `当天暂无待执行任务，有 ${dailyHistory.length} 项已完成历史记录。`
                      : "当天暂无排定任务，点击日历其他日期查看。"
                }}
                <button
                  v-if="
                    !loading && !showCompletedHistory && dailyHistory.length
                  "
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
                        {{ taskKindLabel(item.kind) }}</small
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
                      v-if="
                        item.key === chosenKey && collapsedTask !== item.key
                      "
                      class="agenda-expanded"
                    >
                      <p
                        v-if="source?.reason || item.reason"
                        class="agenda-reason"
                      >
                        {{ source?.reason || item.reason }}
                      </p>
                      <div class="ep-actions">
                        <RouterLink
                          v-if="source && source.kind === 'practice'"
                          class="ep-button primary ep-btn-sm"
                          :to="{
                            path: '/assessment',
                            query: { course: source.courseId, kind: 'retest' },
                          }"
                          >去定向练习</RouterLink
                        >
                        <button
                          v-else-if="
                            source &&
                            !showDraft &&
                            !viewingHistory &&
                            source.kind !== 'optional_diagnostic'
                          "
                          type="button"
                          class="primary ep-btn-sm"
                          @click="inspectTask(source.taskKey)"
                        >
                          打开复习资料
                        </button>
                        <RouterLink
                          v-else-if="source && taskReading(source)"
                          class="ep-button primary ep-btn-sm"
                          :to="taskReading(source)!"
                          >打开复习资料</RouterLink
                        >
                        <button
                          v-if="
                            source &&
                            !showDraft &&
                            !viewingHistory &&
                            canStudy(source) &&
                            !item.done
                          "
                          class="ep-btn-sm"
                          :disabled="busy"
                          @click="handleRemoteTaskProgress(source, 'completed')"
                        >
                          标为已完成
                        </button>
                        <button
                          v-else-if="
                            source?.undoCompletion &&
                            !showDraft &&
                            !viewingHistory
                          "
                          class="ep-btn-sm"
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
                          type="button"
                          class="ep-btn-sm"
                          @click="inspectTask(item.key)"
                        >
                          详情
                        </button>
                      </div>
                    </div>
                  </div>
                </template>
              </div>
            </div>

            <div class="plan-version-links">
              <RouterLink
                class="ep-button tone-teal plan-shortcut-btn"
                :to="availabilityLink"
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
          </div>
        </section>

        <!-- Tab 4: Named Plans Library -->
        <PlanLibraryPanel
          v-show="railTab === 'plans'"
          :active-plan="remote"
          :versions="remoteVersions"
          :drafts="openDrafts"
          :viewing-version-id="viewingHistory?.id ?? null"
          :viewing-draft-id="showDraft ? (remoteDraft?.draftId ?? null) : null"
          :course-name-map="courseNameMap"
          :busy="blocked"
          @view-active="handleViewActiveFromLibrary"
          @inspect-version="inspectVersion"
          @activate-version="handleActivateVersion"
          @rename-version="handleRenameVersion"
          @open-draft="handleOpenDraftById"
          @open-chat="handleStartNewPlanChat"
        />
      </aside>

      <!-- Far-Right Vertical Icon Rail (Reclaim.ai Style) -->
      <nav class="plan-icon-rail" aria-label="规划侧栏切换">
        <button
          type="button"
          class="rail-collapse-btn"
          :title="railOpen ? '收起侧栏' : '展开侧栏'"
          :aria-label="railOpen ? '收起侧栏' : '展开侧栏'"
          @click="toggleRailDrawer"
        >
          <ArrowRight v-if="railOpen" class="ep-icon" aria-hidden="true" />
          <ArrowLeft v-else class="ep-icon" aria-hidden="true" />
        </button>

        <button
          type="button"
          class="rail-tab-btn"
          :aria-pressed="railOpen && railTab === 'chat'"
          @click="selectRailTab('chat')"
        >
          <span class="rail-icon-wrap tone-chat">
            <MagicStick class="ep-icon" aria-hidden="true" />
            <i v-if="pendingJobId" class="rail-dot-live" aria-hidden="true" />
          </span>
          <span class="rail-label">对话</span>
        </button>

        <button
          type="button"
          class="rail-tab-btn"
          :aria-pressed="railOpen && railTab === 'issues'"
          @click="selectRailTab('issues')"
        >
          <span class="rail-icon-wrap tone-issues">
            <Warning class="ep-icon" aria-hidden="true" />
            <em v-if="totalIssueCount > 0" class="rail-badge badge-amber">{{
              totalIssueCount > 99 ? "99+" : totalIssueCount
            }}</em>
          </span>
          <span class="rail-label">预警</span>
        </button>

        <button
          type="button"
          class="rail-tab-btn"
          :aria-pressed="railOpen && railTab === 'tasks'"
          @click="selectRailTab('tasks')"
        >
          <span class="rail-icon-wrap tone-tasks">
            <Checked class="ep-icon" aria-hidden="true" />
            <em v-if="pendingTaskCount > 0" class="rail-badge badge-green">{{
              pendingTaskCount > 99 ? "99+" : pendingTaskCount
            }}</em>
          </span>
          <span class="rail-label">任务</span>
        </button>

        <button
          type="button"
          class="rail-tab-btn"
          :aria-pressed="railOpen && railTab === 'plans'"
          @click="selectRailTab('plans')"
        >
          <span class="rail-icon-wrap tone-plans">
            <FolderOpened class="ep-icon" aria-hidden="true" />
            <em
              v-if="remoteVersions.length + openDrafts.length > 0"
              class="rail-badge badge-slate"
              >{{ remoteVersions.length + openDrafts.length }}</em
            >
          </span>
          <span class="rail-label">方案</span>
        </button>
      </nav>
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
.review-suggestion {
  margin: 10px 12px;
  padding: 12px;
  border: 1px solid var(--line);
  background: var(--surface-alt);
  border-radius: 9px;
  font-size: 13px;
  line-height: 1.65;
  max-height: 35%;
  overflow: auto;
  flex-shrink: 0;
}
.review-suggestion p,
.review-suggestion .ep-actions {
  margin-top: 8px;
}

.plan-page {
  min-width: 0;
}
.planner-head {
  margin-bottom: 12px;
}
.plan-title-row {
  flex-wrap: wrap;
  gap: 8px;
}
.plan-title-editable {
  cursor: text;
  border-radius: 8px;
  padding: 2px 6px;
  margin: -2px -6px;
  transition: background var(--ease);
}
.plan-title-editable:hover {
  background: var(--surface-alt);
}
.settings-scope-mode {
  display: grid;
  gap: 6px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line-soft);
}
.settings-scope-label {
  font-size: var(--text-caption);
  font-weight: 650;
  color: var(--ink);
}
.header-rename-form {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.header-rename-input {
  min-height: 34px;
  min-width: 220px;
  padding: 4px 10px;
  font-size: 16px;
  font-weight: 600;
}
.preview-banner {
  margin-bottom: 14px;
  border-inline-start: 3px solid var(--accent);
}
.preview-banner small {
  display: block;
  margin-top: 2px;
}

/* Reclaim.ai 3-Track Shell */
.plan-reclaim-shell {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(356px, 31vw, 440px) 60px;
  gap: 14px;
  align-items: start;
}
.plan-reclaim-shell.rail-collapsed {
  grid-template-columns: minmax(0, 1fr) 60px;
}
.plan-main-col,
.plan-copilot-drawer {
  min-width: 0;
}
.plan-copilot-drawer {
  position: sticky;
  top: 14px;
}

/* Far-Right Vertical Icon Rail */
.plan-icon-rail {
  position: sticky;
  top: 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 10px 6px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow);
}
.rail-collapse-btn {
  width: 36px;
  height: 32px;
  min-height: 32px;
  padding: 0;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
}
.rail-collapse-btn:hover {
  background: var(--surface-alt);
  color: var(--ink);
}
.rail-tab-btn {
  width: 48px;
  padding: 6px 2px;
  min-height: 54px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border-radius: 10px;
  border: 1px solid transparent;
  background: transparent;
  box-shadow: none;
  color: var(--muted);
  transition:
    background var(--ease),
    border-color var(--ease),
    color var(--ease);
}
.rail-tab-btn:hover {
  background: var(--surface-alt);
  color: var(--ink);
}
.rail-tab-btn[aria-pressed="true"] {
  background: var(--soft);
  border-color: var(--soft-line);
  color: var(--accent);
}
.rail-icon-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
}
.rail-icon-wrap.tone-chat {
  color: light-dark(#4f46e5, #a5b4fc);
  background: light-dark(#eef2ff, #1e2246);
}
.rail-icon-wrap.tone-issues {
  color: light-dark(#d97706, #fbbf24);
  background: light-dark(#fef3c7, #3a2a12);
}
.rail-icon-wrap.tone-tasks {
  color: light-dark(#15803d, #6ee7b7);
  background: light-dark(#dcfce7, #153425);
}
.rail-icon-wrap.tone-plans {
  color: light-dark(#334155, #cbd5e1);
  background: light-dark(#f1f5f9, #1f2937);
}
.rail-label {
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}
.rail-badge {
  position: absolute;
  top: -5px;
  right: -7px;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: 999px;
  font-style: normal;
  font-size: 10px;
  font-weight: 700;
  line-height: 17px;
  text-align: center;
  color: #fff;
}
.rail-badge.badge-amber {
  background: #e15a3f;
}
.rail-badge.badge-green {
  background: #22a06b;
}
.rail-badge.badge-slate {
  background: #64748b;
}
.rail-dot-live {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #4f46e5;
  box-shadow: 0 0 0 2px var(--surface);
  animation: rail-pulse 1.3s ease-in-out infinite;
}
@keyframes rail-pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.45;
    transform: scale(0.8);
  }
}

/* Shared Right Side Panel Shell (Issues & Tasks Tabs) */
.side-panel {
  display: flex;
  flex-direction: column;
  height: calc(100dvh - 126px);
  min-height: 600px;
  max-height: 920px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow);
  overflow: hidden;
}
.side-panel-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-alt);
}
.side-panel-head h2 {
  font-size: 15px;
  margin: 0;
}
.side-panel-head small {
  font-size: 12px;
}
.side-panel-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: thin;
  padding: 14px;
  display: grid;
  align-content: start;
  gap: 14px;
}

/* Issues Tab Cards */
.issue-reclaim-card {
  display: grid;
  gap: 10px;
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--surface-alt);
}
.issue-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.issue-pill-danger {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  background: light-dark(#ffe4e6, #4a1c24);
  color: light-dark(#b91c1c, #fca5a5);
}
.issue-pill-warn {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  background: var(--warning-soft);
  color: var(--warning);
}
.issue-task-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 8px;
}
.issue-task-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
}
.issue-task-list strong {
  display: block;
  font-size: 13px;
}
.issue-desc {
  margin: 0;
  font-size: 13px;
  color: var(--ink);
  line-height: 1.5;
}
.issue-all-clear {
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 6px;
  padding: 28px 16px;
  border-radius: 12px;
  border: 1px dashed var(--line);
  background: var(--surface-alt);
}
.issue-all-clear p {
  margin: 0;
  font-size: 13px;
}
.clear-icon {
  width: 28px;
  height: 28px;
  padding: 6px;
  border-radius: 50%;
  background: var(--positive-soft);
  color: var(--positive);
}
.draft-rename-field {
  display: grid;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.draft-rename-field .ep-control {
  min-height: 34px;
  padding: 4px 10px;
  font-size: 13px;
}
.issue-conflict-box {
  display: grid;
  gap: 8px;
}
.diff-detail-list {
  margin-top: 6px;
  font-size: 12.5px;
}

/* Task Detail Popover */
.task-popover {
  margin: auto;
  width: min(500px, calc(100vw - 32px));
  padding: 22px;
}
.task-popover.task-popover-wide {
  width: min(1060px, calc(100vw - 32px));
}
.popover-title-wrap {
  display: grid;
  gap: 8px;
  min-width: 0;
}
.popover-title-wrap h3 {
  margin: 0;
  font-size: 17px;
}
.popover-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.popover-time {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--muted);
}
.popover-reason-box {
  display: grid;
  gap: 5px;
  padding: 12px 14px;
  border-radius: 10px;
  background: light-dark(#f0f4ff, #1b2238);
  border: 1px solid light-dark(#c7d2fe, #313b64);
}
.popover-reason-kicker {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 700;
  color: light-dark(#4338ca, #a5b4fc);
}
.popover-reason-box p {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--ink);
}
.popover-deps {
  display: grid;
  gap: 8px;
}
.dep-group {
  display: grid;
  gap: 4px;
}
.dep-group small {
  color: var(--muted);
  font-weight: 600;
}
.dep-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.dep-chip {
  min-height: 28px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: var(--surface-alt);
  border: 1px solid var(--line);
  color: var(--ink);
}
.dep-chip[data-done="true"] {
  background: var(--positive-soft);
  border-color: var(--teal-line);
  color: var(--positive);
}

/* Plan Tabs & Calendar Card */
.plan-tabs,
.calendar-tools,
.legend,
.progress-row,
.metrics,
.views {
  display: flex;
  align-items: center;
  gap: 8px;
}
.plan-card-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 48px;
  margin: -16px -16px 10px;
  padding: 0 16px;
  border-bottom: 1px solid var(--line-soft);
}
.plan-tabs {
  display: flex;
  align-items: center;
  gap: 16px;
  margin: 0;
  border-bottom: 0;
}
.plan-tabs button,
.plan-card-topbar .plan-tabs-right,
.legend button {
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
  font-size: 11px;
}
.plan-tabs-right,
.views {
  margin-left: auto;
}
.plan-calendar.ep-card {
  padding: 16px;
  min-width: 0;
  min-height: calc(100dvh - 126px);
}
.plan-calendar h2 {
  font-size: 16px;
  margin: 0;
}
.calendar-tools {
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

/* Single-Line Reclaim Semantic Legend + Course Dots */
.legend {
  flex-direction: row;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  margin: 6px 0 8px;
  font-size: 12px;
}
.sem-chip,
.course-chip-dot {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  white-space: nowrap;
}
.legend-sep {
  width: 1px;
  height: 12px;
  background: var(--line);
}
.sem-chip i {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 3px;
}
.sem-focus i {
  background: light-dark(#34a853, #1e7e45);
}
.sem-review i {
  background: light-dark(#c6ebd0, #1f4d35);
  border: 1px solid light-dark(#7ad194, #2e7a52);
}
.sem-practice i {
  background: light-dark(#6366f1, #4f46e5);
}
.sem-diagnostic i {
  background: light-dark(#bae6fd, #1e405b);
  border: 1px solid light-dark(#38bdf8, #38bdf8);
}
.sem-conflict i {
  background: light-dark(#fecdd3, #6b222d);
  border: 1px solid light-dark(#e11d48, #fb7185);
}
.sem-completed i {
  background: light-dark(#e2e8f0, #334155);
}
.legend .legend-toggle {
  margin-left: auto;
  min-height: 24px;
  padding: 2px 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  white-space: nowrap;
}
.legend em {
  width: 28px;
  height: 16px;
  background: var(--input-line);
  border-radius: 16px;
  padding: 2px;
}
.legend em:before {
  content: "";
  display: block;
  width: 12px;
  height: 12px;
  background: white;
  border-radius: 50%;
}
.legend [aria-checked="true"] em {
  background: var(--accent-fill);
}
.legend [aria-checked="true"] em:before {
  margin-left: auto;
}

/* Course Accent Dots */
.course-0,
:deep(.fc-event.course-0) {
  --dot: #356be5;
}
.course-1,
:deep(.fc-event.course-1) {
  --dot: #12ac98;
}
.course-2,
:deep(.fc-event.course-2) {
  --dot: #9163da;
}
.course-3,
:deep(.fc-event.course-3) {
  --dot: #e08b24;
}
.course-chip-dot i,
.agenda-pick i {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--dot);
}

/* FullCalendar Shell + Reclaim Multi-Semantic Color Blocks */
.plan-calendar-shell {
  overflow: auto;
  border-radius: 8px;
}
.plan-calendar-shell :deep(.fc) {
  --fc-border-color: var(--line);
  --fc-page-bg-color: var(--surface);
  --fc-today-bg-color: light-dark(#f4f8ff, #171e28);
  font-size: 12px;
}
.plan-calendar-shell :deep(.fc-col-header-cell) {
  padding: 7px 0;
  background: var(--surface-alt);
}
.plan-calendar-shell :deep(.fc-day-today .fc-col-header-cell-cushion) {
  background: var(--accent-fill);
  border-radius: 14px;
  color: white;
  padding: 3px 8px;
}
.plan-calendar-shell :deep(.fc-timegrid-slot) {
  height: 36px;
}
.plan-calendar-shell :deep(.fc-timegrid-slot-label) {
  vertical-align: top;
  color: var(--muted);
  padding: 0 4px;
}
.plan-calendar-shell :deep(.fc-event) {
  border-radius: 8px;
  overflow: hidden;
  border-width: 1px;
  border-style: solid;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
  transition:
    transform 120ms ease,
    filter 120ms ease;
}
.plan-calendar-shell :deep(.fc-event:hover) {
  filter: brightness(0.97);
}
.plan-calendar-shell :deep(.fc-timegrid-event-harness > .fc-timegrid-event) {
  margin: 1px 2px 3px 1px;
}

/* 1. High-Priority Focus Block — Reclaim Vibrant Emerald */
.plan-calendar-shell :deep(.fc-event.tone-focus) {
  --event-ink: #ffffff;
  --event-sub: rgba(255, 255, 255, 0.85);
  background: light-dark(#34a853, #1e7e45);
  border-color: light-dark(#2b9348, #279955);
}
/* 2. Regular Review Block — Reclaim Soft Mint */
.plan-calendar-shell :deep(.fc-event.tone-review) {
  --event-ink: light-dark(#15522b, #a7f3d0);
  --event-sub: light-dark(#2b6e42, #6ee7b7);
  background: light-dark(#dcf3e2, #173626);
  border-color: light-dark(#a3dfb4, #285d40);
}
/* 3. Practice / Drill Block — Reclaim Periwinkle / Royal Indigo */
.plan-calendar-shell :deep(.fc-event.tone-practice) {
  --event-ink: #ffffff;
  --event-sub: rgba(255, 255, 255, 0.86);
  background: light-dark(#6366f1, #4f46e5);
  border-color: light-dark(#4f46e5, #6366f1);
}
/* 4. Optional Diagnostic Block — Sky Tint */
.plan-calendar-shell :deep(.fc-event.tone-diagnostic) {
  --event-ink: light-dark(#0c4a6e, #bae6fd);
  --event-sub: light-dark(#0369a1, #7dd3fc);
  background: light-dark(#e0f2fe, #143247);
  border-color: light-dark(#7dd3fc, #23587b);
  border-style: dashed;
}
/* 5. Conflict / Overdue Alert Block — Reclaim Coral Rose */
.plan-calendar-shell :deep(.fc-event.tone-conflict) {
  --event-ink: light-dark(#9f1239, #fecdd3);
  --event-sub: light-dark(#be123c, #fda4af);
  background: light-dark(#ffe4e6, #4a1c24);
  border-color: light-dark(#fda4af, #9f1239);
  border-left: 3px solid light-dark(#e11d48, #fb7185);
}
/* 6. Completed Block — Reclaim Neutral Soft Gray */
.plan-calendar-shell :deep(.fc-event.tone-completed) {
  --event-ink: light-dark(#64748b, #94a3b8);
  --event-sub: light-dark(#94a3b8, #64748b);
  background: light-dark(#eef1f5, #222b3a);
  border-color: light-dark(#dbe2ea, #334155);
}
/* Exam Block */
.plan-calendar-shell :deep(.fc-event.exam-event) {
  --event-ink: light-dark(#a31326, #fecdd3);
  background: light-dark(#ffe0e4, #4c1722);
  border-color: light-dark(#f43f5e, #be123c);
  border-left: 3px solid #c42d40;
}

.exam-legend {
  color: var(--danger, #bd293a);
  font-weight: 650;
}
.plan-calendar-shell :deep(.exam-label) {
  white-space: normal;
  cursor: default;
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
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  align-items: flex-start;
  gap: 2px;
  padding: 4px 6px;
  overflow: hidden;
  background: transparent;
  box-shadow: none;
  border: 0;
  border-radius: 0;
  color: var(--event-ink);
  text-align: left;
  font-size: 12px;
}
.plan-calendar-shell :deep(.event-title-line) {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  width: 100%;
  min-width: 0;
}
.plan-calendar-shell :deep(.event-course-dot) {
  flex: none;
  width: 7px;
  height: 7px;
  margin-top: 4px;
  border-radius: 50%;
  background: var(--dot);
  box-shadow: 0 0 0 1.5px rgba(255, 255, 255, 0.75);
}
.plan-calendar-shell :deep(.calendar-task-content strong) {
  flex: 1;
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.28;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-weight: 650;
}
.plan-calendar-shell :deep(.event-check) {
  flex: none;
  font-size: 11px;
  font-weight: 700;
}
.plan-calendar-shell :deep(.event-sub-meta) {
  font-size: 10.5px;
  line-height: 1.2;
  color: var(--event-sub, var(--event-ink));
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
  padding-left: 12px;
}
.plan-calendar-shell
  :deep(.fc-timegrid-event.short-study .calendar-task-content) {
  justify-content: flex-start;
  gap: 3px;
  padding: 4px 3px;
}
.plan-calendar-shell :deep(.fc-timegrid-event.short-study .event-title-line) {
  align-items: flex-start;
  gap: 3px;
}
.plan-calendar-shell :deep(.fc-timegrid-event.short-study .event-course-dot) {
  margin-top: 4px;
  width: 6px;
  height: 6px;
}
.plan-calendar-shell :deep(.fc-timegrid-event.short-study strong) {
  line-height: 1.2;
  font-size: 11.5px;
}
.plan-calendar-shell :deep(.fc-timegrid-event.short-study) {
  container-type: size;
}
@container (min-height: 80px) {
  .plan-calendar-shell :deep(.fc-timegrid-event.short-study strong) {
    -webkit-line-clamp: 4;
  }
}
.plan-calendar-shell :deep(.short-task-hours) {
  letter-spacing: -0.2px;
  font:
    10px Arial,
    sans-serif;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  color: var(--event-sub, var(--event-ink));
  white-space: nowrap;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}
.plan-calendar-shell :deep(.task-done strong) {
  text-decoration: line-through;
  text-decoration-thickness: 1px;
}
.plan-calendar-shell :deep(button.calendar-task-content:focus-visible) {
  outline: 2px solid var(--event-ink);
  outline-offset: -2px;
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
  padding: 7px 0;
}
.plan-calendar-shell :deep(.fc-timegrid-event-harness) {
  margin-bottom: 1px;
}

/* Task Details Table under Calendar */
.plan-task-details {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
  scroll-margin-top: 85px;
}
.plan-task-details summary {
  cursor: pointer;
  font-size: var(--text-ui);
  font-weight: 600;
  color: var(--accent);
}
.plan-task-details li {
  scroll-margin-block: 100px;
}
.plan-task-details .task-located {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 6%, var(--surface));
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
.task-record {
  border-inline-start: 3px solid var(--accent, #3868cf);
  background: color-mix(
    in srgb,
    var(--accent, #3868cf) 6%,
    var(--surface-elevated)
  );
}
.task-record-main {
  display: grid;
  gap: 2px;
  flex: 1;
  min-width: 220px;
}
.task-record-reason {
  font-size: 12px;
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
  border-inline-start-color: var(--line);
}
.task-record[data-completed="true"] .task-record-main > span:first-child {
  text-decoration: line-through;
  text-decoration-thickness: 1px;
}

/* Tasks Tab Progress & Agenda */
.plan-week-box {
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--surface-alt);
}
.plan-ring {
  width: 78px;
  height: 78px;
  padding: 6px;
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
  font-size: 18px;
  line-height: 1.15;
}
.progress-row,
.metrics {
  justify-content: space-around;
}
.metrics {
  margin-top: 10px;
  padding-top: 10px;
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
.plan-week-box b {
  display: block;
  font-size: 16px;
  margin-top: 2px;
}
.plan-week-box small {
  color: var(--muted);
  font-size: 12px;
}
.agenda-section {
  display: grid;
  gap: 8px;
}
.agenda-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.agenda-head h3 {
  margin: 0;
  font-size: 14px;
}
.agenda-list {
  max-height: min(42dvh, 22rem);
}
.agenda-item {
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
  background: var(--surface);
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
  gap: 3px 8px;
  border: none;
  box-shadow: none;
  background: none;
  text-align: left;
  padding: 10px;
  white-space: normal;
}
.agenda-pick strong {
  overflow-wrap: anywhere;
  min-width: 0;
  font-size: 13px;
}
.agenda-pick small {
  grid-column: 2/4;
  color: var(--muted);
  font-size: 12px;
}
.agenda-pick span {
  grid-area: 1/3;
  color: var(--accent);
  font-size: 11px;
}
.agenda-expanded {
  display: grid;
  gap: 8px;
  padding: 0 10px 10px;
}
.agenda-reason {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
  font-size: 12px;
  color: var(--muted);
  line-height: 1.5;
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

/* Shared Draft / Dialog / Banner Styles */
.plan-draft-box {
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--surface-alt);
  scroll-margin-top: 85px;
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
  padding-top: 4px;
}
.plan-draft-actions button {
  width: 100%;
}
.plan-version-links {
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: var(--space-2);
  padding-top: 10px;
  border-top: 1px solid var(--line-soft);
}
.plan-shortcut-btn {
  width: 100%;
  min-height: 36px;
  padding-inline: 10px;
  box-shadow: var(--shadow);
}
.plan-pending {
  border-color: color-mix(in srgb, #c88932 32%, var(--line));
  border-inline-start-color: #c88932;
  background: var(--warning-soft);
  color: var(--warning);
  margin-bottom: 12px;
}
.update-notice {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 14px;
  padding: 16px 20px;
}
.update-notice > .ep-icon {
  width: 24px;
  height: 24px;
}
.update-notice h2 {
  margin: 0;
  color: var(--ink);
  font-size: 16px;
}
.update-notice p {
  margin: 4px 0 0;
  color: var(--ink);
  font-size: 13.5px;
  line-height: 1.5;
}
.plan-consent-recovery {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 12px;
}
.plan-consent-recovery p {
  margin: 4px 0 0;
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
  padding: 3px 8px;
  border-radius: 6px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
  font-size: var(--text-caption);
  color: var(--muted);
}
.draft-change-pill strong {
  color: var(--ink);
}
.plan-generation {
  margin: 0;
  min-width: 0;
  display: grid;
  gap: 16px;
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
.plan-panel[open] {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  padding: 24px;
  max-width: calc(100vw - 28px);
  overflow: auto;
}
.plan-panel:not([open]) {
  display: none;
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
  padding: 12px 14px;
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.55;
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
.plan-panel .plan-version-links:has(> :only-child) {
  grid-template-columns: 1fr;
}
#plan-title {
  scroll-margin-top: 88px;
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
.ep-badge[data-tone="indigo"] {
  background: light-dark(#eef2ff, #1e2246);
  color: light-dark(#4338ca, #a5b4fc);
  border-color: light-dark(#c7d2fe, #313b64);
}

/* Responsive Breakpoints */
@media (max-width: 1180px) {
  .plan-reclaim-shell,
  .plan-reclaim-shell.rail-collapsed {
    grid-template-columns: minmax(0, 1fr);
  }
  .plan-icon-rail {
    position: static;
    order: -1;
    flex-direction: row;
    justify-content: flex-start;
    overflow-x: auto;
    padding: 8px;
  }
  .rail-collapse-btn {
    display: none;
  }
  .rail-tab-btn {
    width: auto;
    min-height: 40px;
    padding: 6px 12px;
    flex-direction: row;
    gap: 8px;
  }
  .plan-copilot-drawer {
    position: static;
  }
  .side-panel {
    height: auto;
    min-height: 360px;
    max-height: none;
  }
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
  .plan-calendar.ep-card {
    padding: 10px;
  }
  .plan-calendar-shell :deep(.fc:has(.fc-timeGridWeek-view)) {
    min-width: 590px;
  }
  .plan-consent-recovery {
    flex-direction: column;
    align-items: stretch;
  }
}
@media (max-width: 520px) {
  .plan-panel[open] {
    padding: 16px;
  }
  .move-fields,
  .plan-panel .plan-version-links {
    grid-template-columns: 1fr;
  }
}
</style>
