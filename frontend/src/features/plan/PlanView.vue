<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import FullCalendar from "@fullcalendar/vue3";
import dayGrid from "@fullcalendar/daygrid";
import type { CalendarOptions } from "@fullcalendar/core";
import zhCn from "@fullcalendar/core/locales/zh-cn";
import { apiClient, mockEnabled } from "../../api";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";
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
const remote = ref<Schema["PlanVersion"] | null>(null);
const loading = ref(false);
const error = ref("");
const dailyMinutes = browserState(
  "ep-demo-daily-minutes",
  180,
  mockEnabled ? "localStorage" : undefined,
);
const showDraft = ref(mockEnabled && draft.value !== null);
const issues = computed(() =>
  draft.value ? validateDraft(draft.value, dailyMinutes.value) : [],
);
const confirmedTasks = computed<CalendarTask[]>(() =>
  mockEnabled
    ? currentTasks.value
    : (remote.value?.tasks ?? []).map((item) => ({
        key: item.taskKey,
        title: item.title,
        start: item.startAt,
        end: item.endAt,
        courseId: item.courseId,
        done: item.status === "completed",
        required: item.required,
        executionState: item.executionState,
      })),
);
const visible = computed(() =>
  mockEnabled && showDraft.value && draft.value
    ? draft.value
    : confirmedTasks.value,
);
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
async function refresh() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    remote.value = (
      await apiClient.get<Schema["CurrentPlanResponse"]>("/plans/current")
    ).plan;
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "无法读取正式计划。";
  } finally {
    loading.value = false;
  }
}
onMounted(refresh);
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
          : "当前计划以服务端返回的版本为准。"
      }}
    </p>
    <p v-if="loading" role="status">正在查看当前计划…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>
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
      <h2>{{ showDraft && draft ? "待确认计划草案" : "当前计划" }}</h2>
      <p v-if="!visible.length && !loading">暂无任务。</p>
      <FullCalendar :options="calendar" />
      <ul class="ep-list">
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
