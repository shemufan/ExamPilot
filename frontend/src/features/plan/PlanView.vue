<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import FullCalendar from "@fullcalendar/vue3";
import dayGrid from "@fullcalendar/daygrid";
import type { CalendarOptions, DatesSetArg } from "@fullcalendar/core";
import {
  Calendar,
  Check,
  Lock,
  Refresh,
  Timer,
  Warning,
} from "@element-plus/icons-vue";
import zhCn from "@fullcalendar/core/locales/zh-cn";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import { useCourses } from "../../workspace/courses";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";
import { getJob } from "../materials/data";
import {
  confirmPlanDraft,
  createManualAdjustmentDraft,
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
const { courses, select, refresh: loadCourses } = useCourses();
const router = useRouter();
const expandedTasks = ref(false);
const remote = ref<Schema["PlanVersion"] | null>(null);
const remoteDraft = ref<Schema["PlanDraft"] | null>(null);
const remoteVersions = ref<Schema["PlanVersionSummary"][]>([]);
const viewingHistory = ref<Schema["PlanVersion"] | null>(null);
const pendingJobId = ref("");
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
function generate() {
  if (mockEnabled) createDraft();
  else void startRemoteDraft(remote.value ? "replan" : "initial");
}
function publish() {
  if (!canPublish.value) return;
  if (mockEnabled) confirm();
  else void handleConfirmRemoteDraft();
}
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
function updateCalendarRange({ start, end }: DatesSetArg) {
  calendarRange.value = { start: start.valueOf(), end: end.valueOf() };
}
const calendar = computed<CalendarOptions>(() => ({
  plugins: [dayGrid],
  initialView: "dayGridWeek",
  locale: zhCn,
  firstDay: 0,
  height: "auto",
  datesSet: updateCalendarRange,
  headerToolbar: { left: "prev title next", center: "", right: "today" },
  eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
  events: visible.value.map((item) => ({
    id: item.key,
    title: item.title,
    start: item.start,
    end: item.end,
    classNames: [
      item.done
        ? "task-done"
        : item.required
          ? "task-required"
          : "task-optional",
      courses.value.findIndex((course) => course.id === item.courseId) % 2 === 1
        ? "task-secondary"
        : "task-main",
    ],
    extendedProps: {
      course:
        courses.value.find((course) => course.id === item.courseId)?.name ?? "",
      minutes: Math.round(
        (Date.parse(item.end) - Date.parse(item.start)) / 60000,
      ),
      done: item.done,
    },
  })),
}));

function formatError(cause: unknown, fallback: string) {
  if (cause instanceof ApiError) return `${cause.code} · ${cause.message}`;
  return cause instanceof Error ? cause.message : fallback;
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
    const activeDraft = drafts.find((item) => item.status === "draft");
    if (activeDraft) {
      remoteDraft.value = await getPlanDraft(activeDraft.draftId);
    } else {
      remoteDraft.value = null;
      showDraft.value = false;
    }
  } catch (cause) {
    error.value = formatError(cause, "无法读取正式计划。");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadCourses();
  void refresh();
});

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
      pendingJobStatus.value = `${job.status}（${job.stage}）`;
      if (job.status === "pending" || job.status === "running") {
        timer = setTimeout(tick, 2000);
        return;
      }
      pendingJobId.value = "";
      if (job.status === "succeeded" && job.result?.type === "plan_draft") {
        remoteDraft.value = await getPlanDraft(job.result.draftId);
        showDraft.value = true;
        notice.value = "新计划草案已生成，请核对差异与冲突后显式确认发布。";
      } else if (job.status === "failed" || job.status === "cancelled") {
        error.value = `计划生成${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
      }
    } catch (cause) {
      if (active)
        error.value = formatError(cause, "暂时无法查询计划任务状态。");
    }
  }
  void tick();
});

async function startRemoteDraft(mode: "initial" | "replan" | "manual") {
  if (mockEnabled || busy.value) return;
  const courseIds = courses.value.map((course) => course.id);
  if (!courseIds.length) {
    error.value = "请先创建课程后再生成计划草案。";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    if (mode === "initial") {
      const receipt = await requestInitialPlan(courseIds, crypto.randomUUID());
      pendingJobId.value = receipt.jobId;
      notice.value = `已提交初次规划任务 ${receipt.jobId}…`;
    } else if (mode === "replan" && remote.value) {
      const receipt = await requestReplan(
        courseIds,
        remote.value.id,
        crypto.randomUUID(),
      );
      pendingJobId.value = receipt.jobId;
      notice.value = `已提交重规划任务 ${receipt.jobId}…`;
    } else if (mode === "manual" && remote.value) {
      remoteDraft.value = await createManualAdjustmentDraft(
        courseIds,
        remote.value.id,
        crypto.randomUUID(),
      );
      showDraft.value = true;
      notice.value = "已创建手动改期草案（同步返回，未调用外部模型）。";
    }
  } catch (cause) {
    error.value = formatError(cause, "创建计划草案失败。");
  } finally {
    busy.value = false;
  }
}

const shanghaiDateFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
});

async function adjustRemoteFirstTask(event: Event) {
  if (!remoteDraft.value || busy.value) return;
  const task = remoteDraft.value.tasks.find(
    (item) => item.required && item.status !== "completed",
  );
  const time = (event.target as HTMLInputElement).value;
  if (!task || !time) return;
  busy.value = true;
  error.value = "";
  try {
    const startDate = Number.isNaN(Date.parse(task.startAt))
      ? task.startAt.slice(0, 10)
      : shanghaiDateFormat.format(new Date(task.startAt));
    const normalizedTime = `${time.slice(0, 5)}:00`;
    const fixedStartAt = `${startDate}T${normalizedTime}+08:00`;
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
    showDraft.value = false;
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
    showDraft.value = false;
    notice.value = "已放弃草案，原正式计划保持有效。";
  } catch (cause) {
    error.value = formatError(cause, "放弃草案失败。");
  } finally {
    busy.value = false;
  }
}

async function handleRemoteTaskProgress(
  task: Schema["StudyTask"],
  nextStatus: Schema["TaskStatus"],
) {
  if (!remote.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const res = await updateTaskProgress(
      remote.value.id,
      task,
      nextStatus,
      crypto.randomUUID(),
    );
    notice.value = res.planImpact.reviewSuggested
      ? `进度已更新；建议评估重规划：${res.planImpact.reasons.join("；")}`
      : `任务「${task.title}」进度已更新。`;
    await refresh();
  } catch (cause) {
    error.value = formatError(cause, "更新任务进度失败。");
  } finally {
    busy.value = false;
  }
}

async function inspectVersion(versionId: string) {
  if (!versionId) {
    viewingHistory.value = null;
    return;
  }
  try {
    viewingHistory.value = await getPlanVersion(versionId);
    showDraft.value = false;
  } catch (cause) {
    error.value = formatError(cause, "无法加载历史计划版本。");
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
const executionStateLabels = {
  needs_adjustment: "需调整",
  unavailable: "不可用",
};
const taskStatusLabels: Record<Schema["TaskStatus"], string> = {
  not_started: "未开始",
  in_progress: "进行中",
  completed: "已完成",
};
const versionStatusLabels: Record<Schema["PlanVersionStatus"], string> = {
  active: "生效中",
  superseded: "已替代",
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
  moved: "调整时间",
  updated: "更新",
};
const taskListFilter = ref<"all" | "pending" | "completed">("all");
const filteredRemoteTasks = computed(() =>
  (remote.value?.tasks ?? []).filter((task) => {
    if (taskListFilter.value === "pending") return task.status !== "completed";
    if (taskListFilter.value === "completed")
      return task.status === "completed";
    return true;
  }),
);
const versionSelectOptions = computed(() => [
  {
    value: "",
    label: `当前生效版本${remote.value ? `（V${remote.value.versionNumber}）` : ""}`,
  },
  ...remoteVersions.value.map((ver) => ({
    value: ver.id,
    label: `V${ver.versionNumber} · ${versionStatusLabels[ver.status] ?? ver.status} · ${ver.confirmedAt.slice(0, 16)}`,
  })),
]);
function draftTaskTitle(taskKey: string) {
  return (
    remoteDraft.value?.tasks.find((item) => item.taskKey === taskKey)?.title ??
    remote.value?.tasks.find((item) => item.taskKey === taskKey)?.title ??
    taskKey
  );
}
</script>

<template>
  <section aria-labelledby="plan-title">
    <header class="ep-page-head">
      <div>
        <h1 id="plan-title">复习计划与日历</h1>
      </div>
      <div class="ep-actions">
        <button
          type="button"
          class="tone-teal"
          :disabled="busy || loading"
          @click="generate"
        >
          <Refresh class="ep-icon" aria-hidden="true" />{{
            mockEnabled || remote ? "重新规划" : "生成计划草案"
          }}</button
        ><button
          v-if="hasDraft"
          type="button"
          class="primary"
          :disabled="busy || (showDraft && !canPublish)"
          @click="showDraft ? publish() : (showDraft = true)"
        >
          <Check class="ep-icon" aria-hidden="true" />{{
            showDraft ? "批准并应用计划" : "查看待确认草案"
          }}
        </button>
      </div>
    </header>
    <p v-if="loading" role="status">正在查看当前计划…</p>
    <p v-if="pendingJobStatus" role="status">
      计划生成状态 · {{ pendingJobStatus }}
    </p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>

    <div
      v-if="mockEnabled ? draft : remoteDraft"
      class="ep-banner ep-card-head plan-pending"
    >
      <div class="ep-row">
        <Warning class="ep-icon" aria-hidden="true" />
        <strong>计划草案等待确认</strong>
      </div>
      <a
        href="#plan-controls"
        class="ep-button tone-amber"
        @click="showDraft = true"
        >查看草案设置 →</a
      >
    </div>
    <div class="plan-layout">
      <article class="ep-card plan-calendar">
        <h2 class="ep-row">
          <Calendar class="ep-icon" aria-hidden="true" />
          {{
            showDraft && (mockEnabled ? draft : remoteDraft)
              ? "待确认计划草案"
              : viewingHistory
                ? `历史计划 V${viewingHistory.versionNumber}`
                : remote
                  ? `当前计划 V${remote.versionNumber}`
                  : "当前计划"
          }}
        </h2>
        <div class="plan-calendar-shell">
          <FullCalendar :options="calendar">
            <template #eventContent="event">
              <button
                class="calendar-task-content"
                type="button"
                @click="openCalendarTask(event.event.id)"
              >
                <span class="calendar-task-meta"
                  >{{ event.timeText }} ·
                  {{ event.event.extendedProps.minutes }} 分钟</span
                ><strong>{{ event.event.title }}</strong
                ><span class="calendar-task-course"
                  >{{ event.event.extendedProps.course
                  }}<em v-if="event.event.extendedProps.done">已完成</em></span
                >
              </button>
            </template>
          </FullCalendar>
        </div>
        <p v-if="!visible.length && !loading" class="ep-empty">暂无任务</p>
        <details
          v-if="visible.length"
          class="plan-task-details"
          :open="expandedTasks"
          @toggle="expandedTasks = ($event.target as HTMLDetailsElement).open"
        >
          <summary>任务详情与完成记录 · {{ visible.length }} 项</summary>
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
          <ul
            v-if="!mockEnabled && !showDraft && !viewingHistory && remote"
            class="ep-list"
          >
            <li
              v-for="task in filteredRemoteTasks"
              :key="task.taskKey"
              :id="'plan-task-' + task.taskKey"
              tabindex="-1"
              class="ep-actions ep-row-card"
            >
              <span>
                {{ task.title }} · {{ task.required ? "必做" : "可选" }} ·
                {{ taskStatusLabels[task.status] ?? task.status }}（剩余
                {{ task.remainingMinutes }} 分钟）
              </span>
              <span v-if="task.executionState !== 'valid'" class="ep-badge">
                {{ executionStateLabels[task.executionState] }}
              </span>
              <template
                v-if="
                  task.executionState === 'valid' && task.status !== 'completed'
                "
              >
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
          <ul v-else class="ep-list">
            <li
              v-for="item in visible"
              :key="item.key"
              :id="'plan-task-' + item.key"
              tabindex="-1"
              class="ep-row-card"
            >
              {{ item.title }} · {{ item.required ? "必做" : "可选" }}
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
          <header class="ep-card-head">
            <h2 class="ep-row">
              <Timer class="ep-icon" aria-hidden="true" />本周负荷
            </h2>
          </header>
          <div
            class="plan-ring"
            :style="{ '--completion': (weekSummary.percent ?? 0) + '%' }"
            role="img"
            :aria-label="
              '本周计划 ' +
              weekSummary.minutes +
              ' 分钟，必做完成率 ' +
              (weekSummary.percent ?? 0) +
              '%'
            "
          >
            <div>
              <strong>{{ (weekSummary.minutes / 60).toFixed(1) }}h</strong
              ><span>计划时长</span>
            </div>
          </div>
          <dl>
            <dt>日期范围</dt>
            <dd>当前日历周</dd>
            <dt>排定任务</dt>
            <dd>{{ weekSummary.count }} 项</dd>
            <dt>必做任务完成</dt>
            <dd>{{ weekSummary.finished }} / {{ weekSummary.required }}</dd>
          </dl>
        </article>
        <article
          v-if="!mockEnabled"
          id="plan-controls"
          class="ep-card plan-version-card"
        >
          <header class="ep-card-head">
            <h2>计划版本</h2>
            <span class="ep-badge" :data-state="remote ? 'ready' : undefined">{{
              remote ? "生效中 V" + remote.versionNumber : "待发布"
            }}</span>
          </header>

          <div
            v-if="remoteDraft"
            class="ep-tabs plan-view-tabs"
            role="group"
            aria-label="切换计划视图"
          >
            <button
              type="button"
              :aria-pressed="!showDraft"
              @click="showDraft = false"
            >
              当前计划
            </button>
            <button
              type="button"
              :aria-pressed="showDraft"
              @click="showDraft = true"
            >
              待确认草案
            </button>
          </div>

          <div class="plan-version-actions">
            <button
              v-if="!remote"
              class="primary"
              type="button"
              :disabled="busy"
              @click="startRemoteDraft('initial')"
            >
              生成初次计划草案
            </button>
            <template v-else>
              <button
                class="primary"
                type="button"
                :disabled="busy"
                @click="startRemoteDraft('replan')"
              >
                生成重规划草案
              </button>
              <button
                type="button"
                class="tone-indigo"
                :disabled="busy"
                @click="startRemoteDraft('manual')"
              >
                手动改期草案
              </button>
            </template>
          </div>

          <label v-if="remoteVersions.length" class="plan-version-select">
            历史版本
            <AppSelect
              :model-value="viewingHistory?.id ?? ''"
              :options="versionSelectOptions"
              aria-label="历史版本"
              @change="inspectVersion(String($event))"
            />
          </label>

          <div v-if="remoteDraft" class="plan-draft-box ep-fields">
            <div class="ep-card-head">
              <strong>待确认草案</strong>
              <span
                class="ep-badge"
                :data-state="
                  remoteDraft.stale
                    ? 'failed'
                    : remoteDraft.feasibility === 'feasible'
                      ? 'ready'
                      : undefined
                "
                >{{
                  remoteDraft.stale
                    ? "已过期"
                    : (feasibilityLabels[remoteDraft.feasibility] ??
                      remoteDraft.feasibility)
                }}</span
              >
            </div>
            <dl class="plan-draft-meta">
              <dt>规划方式</dt>
              <dd>
                {{ draftModeLabels[remoteDraft.mode] ?? remoteDraft.mode }}
              </dd>
            </dl>
            <label>
              调整首项未完成必做任务时间
              <input
                type="time"
                :disabled="busy"
                @change="adjustRemoteFirstTask"
              />
            </label>
            <div
              v-if="remoteDraft.conflicts.length"
              class="ep-error"
              role="alert"
            >
              <strong>排程冲突（不可发布）：</strong>
              <ul class="ep-list">
                <li v-for="(conflict, idx) in remoteDraft.conflicts" :key="idx">
                  {{ conflict.code }} · {{ conflict.date ?? "全局" }} · 任务：{{
                    conflict.taskKeys.join("、")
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
                  {{ item.title }}（{{ item.reasonCode }}：{{ item.reason }}）
                </li>
              </ul>
            </div>
            <div v-if="remoteDraft.diff.length">
              <strong>与现行计划差异：</strong>
              <ul class="ep-list">
                <li v-for="diff in remoteDraft.diff" :key="diff.taskKey">
                  <strong>{{ draftTaskTitle(diff.taskKey) }}</strong> ·
                  {{ diffChangeLabels[diff.change] ?? diff.change }} ·
                  {{ diff.reason }}
                </li>
              </ul>
            </div>
            <div class="plan-draft-actions">
              <button
                class="primary"
                type="button"
                :disabled="busy || !remoteDraft.canConfirm || remoteDraft.stale"
                @click="handleConfirmRemoteDraft"
              >
                确认并发布正式计划
              </button>
              <button
                type="button"
                class="tone-danger"
                :disabled="busy"
                @click="handleRejectRemoteDraft"
              >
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

          <div
            v-if="draft"
            class="ep-tabs plan-view-tabs"
            role="group"
            aria-label="切换计划视图"
          >
            <button
              type="button"
              :aria-pressed="!showDraft"
              @click="showDraft = false"
            >
              当前计划
            </button>
            <button
              type="button"
              :aria-pressed="showDraft"
              @click="showDraft = true"
            >
              计划草案
            </button>
          </div>

          <div v-if="version" class="plan-version-row">
            <strong>V{{ version }} 正式计划</strong>
            <small>当前生效安排</small>
          </div>

          <div v-if="draft" class="plan-draft-box ep-fields">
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
  </section>
</template>

<style scoped>
.plan-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 298px;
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
  gap: 16px;
}
#plan-controls {
  scroll-margin-top: 80px;
}
.plan-version-card {
  display: grid;
  gap: 14px;
}
.plan-view-tabs {
  width: 100%;
}
.plan-version-actions {
  display: grid;
  gap: 8px;
}
.plan-version-actions button {
  width: 100%;
}
.plan-version-select {
  display: grid;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.plan-version-row {
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
.plan-version-row strong,
.plan-version-row small {
  display: block;
}
.plan-version-row strong {
  font-size: 12.5px;
}
.plan-version-row small {
  margin-top: 2px;
  color: var(--muted);
  font-size: 11px;
}
.plan-draft-box {
  padding: 14px;
  border-radius: 9px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
.plan-draft-meta {
  display: grid;
  grid-template-columns: 1fr auto;
  margin: 0;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line-soft);
  font-size: 12px;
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
  gap: 8px;
  padding-top: 4px;
}
.plan-draft-actions button {
  width: 100%;
}
.plan-version-links {
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.plan-shortcut-btn {
  width: 100%;
  min-height: 38px;
  padding-inline: 10px;
  box-shadow: 0 1px 2px rgba(17, 29, 44, 0.06);
}
.plan-shortcut-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 3px 8px rgba(17, 29, 44, 0.08);
}
.plan-pending {
  border-color: color-mix(in srgb, #c88932 32%, var(--line));
  border-inline-start-color: #c88932;
  background: var(--warning-soft);
  color: var(--warning);
  margin-bottom: 16px;
}
.plan-calendar-shell {
  overflow-x: auto;
  margin-top: 14px;
}
.plan-calendar-shell :deep(.fc) {
  min-width: 560px;
  --fc-border-color: var(--line-soft);
  --fc-today-bg-color: color-mix(in srgb, var(--accent) 4%, var(--surface));
  --fc-page-bg-color: var(--surface);
  --fc-neutral-bg-color: var(--surface-alt);
}
.plan-calendar-shell :deep(.fc-header-toolbar) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}
.plan-calendar-shell :deep(.fc-toolbar-chunk) {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}
.plan-calendar-shell :deep(.fc-toolbar-chunk > *) {
  margin: 0 !important;
}
.plan-calendar-shell :deep(.fc-toolbar-title) {
  font-size: 15px;
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--ink);
  white-space: nowrap;
  padding-inline: 4px;
}
.plan-calendar-shell :deep(.fc-prev-button),
.plan-calendar-shell :deep(.fc-next-button) {
  width: 32px;
  height: 32px;
  min-height: 32px;
  padding: 0;
  display: inline-grid;
  place-items: center;
}
.plan-calendar-shell :deep(.fc-col-header-cell) {
  background: var(--surface-alt);
  padding: 8px 4px;
}
.plan-calendar-shell :deep(.fc-col-header-cell-cushion) {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}
.plan-calendar-shell :deep(.fc-col-header-cell.fc-day-today) {
  background: var(--soft);
}
.plan-calendar-shell
  :deep(.fc-col-header-cell.fc-day-today .fc-col-header-cell-cushion) {
  color: var(--accent);
}
.plan-calendar-shell :deep(.fc-daygrid-day) {
  height: 320px;
}
.plan-calendar-shell :deep(.fc-daygrid-day-top) {
  padding: 4px 6px 2px;
}
.plan-calendar-shell :deep(.fc-daygrid-day-number) {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
  text-decoration: none;
}
.plan-calendar-shell :deep(.fc-daygrid-day-frame) {
  background: linear-gradient(var(--line-soft) 1px, transparent 1px);
  background-size: 100% 60px;
}
.plan-calendar-shell :deep(.fc-daygrid-day-events) {
  padding: 4px 5px 8px;
  margin: 0;
}
.plan-calendar-shell :deep(.fc-daygrid-event-harness) {
  margin: 0 0 7px !important;
}
.plan-calendar-shell :deep(.fc-daygrid-event-harness:last-child) {
  margin-bottom: 0 !important;
}
.plan-calendar-shell :deep(.fc-daygrid-event) {
  margin: 0 !important;
  background: color-mix(in srgb, var(--accent-fill) 5%, var(--surface));
  color: var(--ink);
  border: 1px solid color-mix(in srgb, var(--accent-fill) 18%, var(--line));
  border-inline-start: 3px solid var(--accent-fill);
  border-radius: 7px;
  padding: 0;
  box-shadow: 0 1px 2px rgba(17, 29, 44, 0.04);
  transition:
    border-color 0.14s ease,
    box-shadow 0.14s ease,
    transform 0.14s ease;
}
.plan-calendar-shell :deep(.fc-daygrid-event:hover) {
  border-color: var(--soft-line);
  box-shadow: 0 3px 8px rgba(17, 29, 44, 0.07);
  transform: translateY(-1px);
}
.plan-calendar-shell :deep(.fc-daygrid-event.task-secondary) {
  background: color-mix(in srgb, var(--accent-alt) 6%, var(--surface));
  border-color: color-mix(in srgb, var(--accent-alt) 22%, var(--line));
  border-inline-start-color: var(--accent-alt);
}
.plan-calendar-shell :deep(.fc-daygrid-event.task-main) {
  border-inline-start-color: var(--accent-fill);
}
.plan-calendar-shell :deep(.calendar-task-content) {
  display: grid;
  justify-items: start;
  align-content: start;
  gap: 4px;
  width: 100%;
  min-height: 68px;
  padding: 8px 9px;
  border: 0;
  text-align: left;
  color: inherit;
  background: transparent;
  white-space: normal;
  font-size: 12px;
  line-height: 1.38;
  overflow-wrap: anywhere;
}
.calendar-task-meta {
  font-size: 10.5px;
  font-weight: 500;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.calendar-task-content strong {
  font-size: 12px;
  font-weight: 650;
  color: var(--ink);
}
.calendar-task-course {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  font-size: 10.5px;
  color: var(--muted);
}
.calendar-task-course em {
  font-style: normal;
  font-weight: 650;
  color: var(--positive);
}
.plan-task-details {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.plan-task-details summary {
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent);
}
.plan-task-filter {
  margin-top: 10px;
  max-width: 320px;
}
.plan-calendar-shell :deep(.fc-daygrid-event.task-optional) {
  background: var(--warning-soft);
  border-color: color-mix(in srgb, #c88932 28%, var(--line));
  border-inline-start-color: #c88932;
}
.plan-calendar-shell :deep(.fc-daygrid-event.task-done) {
  background: var(--surface-alt);
  border-color: var(--line-soft);
  border-inline-start-color: var(--positive);
  opacity: 0.82;
}
.plan-calendar-shell :deep(.fc-daygrid-event.task-done strong) {
  color: var(--muted);
  text-decoration: line-through;
}
.plan-calendar-shell :deep(.fc-event-title) {
  white-space: normal;
}
.plan-calendar-shell :deep(.fc-daygrid-event-dot) {
  display: none;
}
.plan-calendar-shell :deep(.fc-daygrid-dot-event .fc-event-title) {
  flex-basis: 100%;
}
.plan-calendar-shell :deep(.calendar-task-content:hover) {
  background: transparent;
  border-color: transparent;
}
.plan-calendar-shell :deep(.fc-daygrid-dot-event) {
  display: block;
  padding: 0;
}
.plan-calendar-shell :deep(.fc-button) {
  background: var(--surface);
  color: var(--ink);
  border-color: var(--line);
  border-radius: 7px;
  min-height: 32px;
  font-size: 12px;
  font-weight: 600;
  padding: 0 12px;
  box-shadow: none;
}
.plan-calendar-shell :deep(.fc-prev-button),
.plan-calendar-shell :deep(.fc-next-button) {
  width: 32px;
  height: 32px;
  padding: 0;
  color: var(--muted);
  display: inline-grid;
  place-items: center;
}
.plan-calendar-shell :deep(.fc-button:hover:not(:disabled)) {
  background: var(--surface-alt);
  color: var(--accent);
  border-color: var(--soft-line);
}
.plan-week {
  display: grid;
  gap: 6px;
}
.plan-ring {
  width: 126px;
  height: 126px;
  margin: 9px auto 6px;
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
.plan-ring span {
  color: var(--muted);
  font-size: 11px;
}
.plan-week dl {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 6px;
  margin-block: 2px;
}
.plan-week dt {
  color: var(--muted);
}
.plan-week dd {
  margin: 0;
  font-weight: 700;
}
@media (max-width: 1040px) {
  .plan-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
