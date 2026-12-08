<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";
import { useCourses } from "../workspace/courses";
import { activeMode, studyModes } from "../workspace/preferences";
import { workspaceRoutes } from "../workspace/routes";

type Schema = components["schemas"];
const { selected, refresh, loading, error, examDays, sprintSuggested } =
  useCourses();
const overview = ref<Schema["Overview"] | null>(null);
const overviewLoading = ref(false);
const overviewError = ref("");
const overviewUnavailable = ref(false);
const unauthenticated = ref(false);
const learningAvailable = computed(() =>
  workspaceRoutes.some((route) => route.path === "/learning"),
);

async function loadOverview() {
  if (mockEnabled || overviewLoading.value) return;
  overviewLoading.value = true;
  overviewError.value = "";
  overviewUnavailable.value = false;
  unauthenticated.value = false;
  try {
    overview.value = await apiClient.get<Schema["Overview"]>("/overview");
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 401) {
      unauthenticated.value = true;
    } else if (cause instanceof ApiError && cause.status === 404) {
      overviewUnavailable.value = true;
    } else {
      overviewError.value =
        cause instanceof Error ? cause.message : "学习总览暂不可用。";
    }
  } finally {
    overviewLoading.value = false;
  }
}

function reloadAll() {
  void refresh();
  void loadOverview();
}

onMounted(reloadAll);
</script>

<template>
  <section aria-labelledby="workspace-title">
    <h1 id="workspace-title">学习概览</h1>
    <p class="intro">选择课程与学习场景，从下一项可执行的任务开始。</p>
    <p v-if="loading || overviewLoading" role="status">正在加载学习概览…</p>
    <p v-if="unauthenticated" class="ep-hint" role="status">
      尚未登录账号。<RouterLink to="/auth">前往登录或注册</RouterLink>
    </p>
    <p v-if="overviewUnavailable" class="ep-hint" role="status">
      学习总览聚合接口待后端接通，当前可直接体验账号、课程与可用时间模块。
    </p>
    <p v-if="error || overviewError" class="ep-error" role="alert">
      {{ overviewError || error }}
      <button type="button" @click="reloadAll">重试</button>
    </p>
    <div class="ep-card">
      <h2>{{ studyModes[activeMode].label }}</h2>
      <p v-if="selected">当前课程 · {{ selected.name }}</p>
      <p v-if="examDays !== null">
        最近考试还有 {{ examDays }} 天<span v-if="sprintSuggested"
          >，可切换为冲刺模式。</span
        >
      </p>
      <RouterLink
        v-if="learningAvailable && selected"
        class="ep-button primary"
        :to="{ path: '/learning', query: { mode: activeMode } }"
      >
        {{ studyModes[activeMode].task }}
      </RouterLink>
      <nav
        v-if="workspaceRoutes.length"
        class="ep-actions"
        aria-label="学习功能"
      >
        <RouterLink
          v-for="feature in workspaceRoutes"
          :key="feature.path"
          class="ep-button"
          :to="feature.path"
        >
          {{ feature.meta.label }}
        </RouterLink>
      </nav>
      <RouterLink v-else to="/health">查看服务状态</RouterLink>
    </div>
    <div v-if="!mockEnabled && overview" class="ep-grid">
      <article class="ep-card">
        <h2>今日任务（{{ overview.today }}）</h2>
        <p v-if="!overview.todayTasks.length">今日暂无已排定任务。</p>
        <ul v-else class="ep-list">
          <li v-for="task in overview.todayTasks" :key="task.taskKey">
            {{ task.title }} · {{ task.required ? "必做" : "可选" }} ·
            {{ task.status }}
          </li>
        </ul>
      </article>
      <article class="ep-card">
        <h2>计划与后台任务</h2>
        <p v-if="overview.currentPlan">
          当前计划版本 V{{ overview.currentPlan.versionNumber }}
        </p>
        <p v-else>尚未发布正式计划。</p>
        <p v-if="overview.jobs.length">
          未终止后台任务：{{ overview.jobs.length }} 项
        </p>
      </article>
    </div>
    <p v-if="mockEnabled" class="ep-hint">
      当前为开发演示，工作区数据仅用于本地复验。
    </p>
  </section>
</template>
