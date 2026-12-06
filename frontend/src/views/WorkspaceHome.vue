<script setup lang="ts">
import { computed, onMounted } from "vue";
import { mockEnabled } from "../api";
import { useCourses } from "../workspace/courses";
import { activeMode, studyModes } from "../workspace/preferences";
import { workspaceRoutes } from "../workspace/routes";

const { selected, refresh, loading, error, examDays, sprintSuggested } =
  useCourses();
const learningAvailable = computed(() =>
  workspaceRoutes.some((route) => route.path === "/learning"),
);
onMounted(refresh);
</script>

<template>
  <section aria-labelledby="workspace-title">
    <h1 id="workspace-title">学习概览</h1>
    <p class="intro">选择课程与学习场景，从下一项可执行的任务开始。</p>
    <p v-if="loading" role="status">正在加载课程…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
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
    <p v-if="mockEnabled" class="ep-hint">
      当前为开发演示，工作区数据仅用于本地复验。
    </p>
  </section>
</template>
