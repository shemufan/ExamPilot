<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import FullCalendar from "@fullcalendar/vue3";
import dayGrid from "@fullcalendar/daygrid";
import type { CalendarOptions } from "@fullcalendar/core";
import zhCn from "@fullcalendar/core/locales/zh-cn";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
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
const { courses, refresh: loadCourses } = useCourses();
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

const calendar = computed<CalendarOptions>(() => ({
  plugins: [dayGrid],
  initialView: "dayGridWeek",
  locale: zhCn,
  height: "auto",
  events: visible.value.map((item) => ({
    id: item.key,
    title: item.title,
    start: item.start,
    end: item.end,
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
    const fixedStartAt = `${task.startAt.slice(0, 10)}T${time}:00+08:00`;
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
</script>

<template>
  <section aria-labelledby="plan-title">
    <h1 id="plan-title">复习计划与日历</h1>
    <p class="intro">
      {{
        mockEnabled
          ? "本地计划需显式确认。草案有冲突时继续显示已应用任务。"
          : "当前计划以服务端返回的版本为准；草案须显式确认后发布，冲突或失败保留原计划。"
      }}
    </p>
    <p v-if="loading" role="status">正在查看当前计划…</p>
    <p v-if="pendingJobStatus" role="status">
      计划生成状态 · {{ pendingJobStatus }}
    </p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>

    <article v-if="!mockEnabled" class="ep-card ep-fields">
      <h2>正式计划与草案操作</h2>
      <div class="ep-actions">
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
            :disabled="busy"
            @click="startRemoteDraft('manual')"
          >
            手动改期草案
          </button>
        </template>
        <button
          v-if="remoteDraft"
          type="button"
          :aria-pressed="showDraft"
          @click="showDraft = !showDraft"
        >
          {{ showDraft ? "查看当前计划" : "查看待确认草案" }}
        </button>
        <RouterLink to="/availability">配置可用时间</RouterLink>
        <RouterLink to="/consents">模型授权</RouterLink>
      </div>

      <label v-if="remoteVersions.length">
        查看计划版本
        <select
          class="ep-control"
          :value="viewingHistory?.id ?? ''"
          @change="inspectVersion(($event.target as HTMLSelectElement).value)"
        >
          <option value="">
            当前生效版本{{ remote ? `（V${remote.versionNumber}）` : "" }}
          </option>
          <option v-for="ver in remoteVersions" :key="ver.id" :value="ver.id">
            V{{ ver.versionNumber }} · {{ ver.status }} ·
            {{ ver.confirmedAt.slice(0, 16) }}
          </option>
        </select>
      </label>

      <div v-if="remoteDraft" class="ep-card ep-fields">
        <h3>
          待确认草案 · {{ remoteDraft.mode }} · 可行性：{{
            remoteDraft.feasibility
          }}
          <span v-if="remoteDraft.stale" class="ep-badge">已过期</span>
        </h3>
        <label>
          调整第一项未完成必做任务开始时间
          <input type="time" :disabled="busy" @change="adjustRemoteFirstTask" />
        </label>
        <div v-if="remoteDraft.conflicts.length" class="ep-error" role="alert">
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
              {{ diff.taskKey }} · {{ diff.change }} · {{ diff.reason }}
            </li>
          </ul>
        </div>
        <div class="ep-actions">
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
            :disabled="busy"
            @click="handleRejectRemoteDraft"
          >
            放弃草案
          </button>
        </div>
      </div>
    </article>

    <article v-if="mockEnabled" class="ep-card">
      <h2>本地演示</h2>
      <div class="ep-actions">
        <button type="button" @click="createDraft">生成计划草案</button>
        <button
          v-if="draft"
          type="button"
          :aria-pressed="showDraft"
          @click="showDraft = !showDraft"
        >
          {{ showDraft ? "查看当前计划" : "查看计划草案" }}
        </button>
        <span v-if="version">已应用版本 V{{ version }}</span>
      </div>
      <div v-if="draft" class="ep-fields">
        <label
          >每日可学习分钟数<input
            v-model.number="dailyMinutes"
            type="number"
            min="15"
            max="720"
        /></label>
        <label
          >调整第一项未完成任务的开始时间<input
            type="time"
            @change="adjustFirst"
        /></label>
        <ul v-if="issues.length" class="ep-error" role="alert">
          <li v-for="message in issues" :key="message">{{ message }}</li>
        </ul>
        <div class="ep-actions">
          <button
            class="primary"
            type="button"
            :disabled="issues.length > 0"
            @click="confirm"
          >
            确认并应用草案
          </button>
          <button type="button" @click="reject">放弃草案</button>
        </div>
      </div>
    </article>

    <article class="ep-card">
      <h2>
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
      <p v-if="!visible.length && !loading">暂无任务。</p>
      <FullCalendar :options="calendar" />
      <ul
        v-if="!mockEnabled && !showDraft && !viewingHistory && remote"
        class="ep-list"
      >
        <li v-for="task in remote.tasks" :key="task.taskKey" class="ep-actions">
          <span>
            {{ task.title }} · {{ task.required ? "必做" : "可选" }} ·
            {{ task.status }}（剩余 {{ task.remainingMinutes }} 分钟）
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
              :disabled="busy"
              @click="handleRemoteTaskProgress(task, 'in_progress')"
            >
              标为进行中
            </button>
            <button
              type="button"
              :disabled="busy"
              @click="handleRemoteTaskProgress(task, 'completed')"
            >
              标为已完成
            </button>
          </template>
        </li>
      </ul>
      <ul v-else class="ep-list">
        <li v-for="item in visible" :key="item.key">
          {{ item.title }} · {{ item.required ? "必做" : "可选" }}
          <label v-if="mockEnabled && (!showDraft || !draft) && item.required"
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
    </article>
  </section>
</template>
