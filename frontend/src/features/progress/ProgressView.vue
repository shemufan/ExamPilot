<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { apiClient, mockEnabled } from "../../api";
import { demoAttempts } from "../assessment/demo";
import { currentTasks, taskStats } from "../plan/demo";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
const { courses, refresh } = useCourses();
const items = ref<Schema["CourseProgress"][]>([]);
const loading = ref(false);
const error = ref("");
const stats = computed(() => taskStats(currentTasks.value));
async function load() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    items.value = (
      await apiClient.get<Schema["ProgressResponse"]>("/progress")
    ).items;
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "学习进度暂不可用。";
  } finally {
    loading.value = false;
  }
}
onMounted(() => {
  void refresh();
  void load();
});
</script>

<template>
  <section aria-labelledby="progress-title">
    <h1 id="progress-title">学习进度</h1>
    <p class="intro">任务完成情况和测评得分分别呈现。</p>
    <p v-if="loading" role="status">正在加载学习进度…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="load">重试</button>
    </p>
    <div v-if="mockEnabled" class="ep-grid">
      <article class="ep-card">
        <h2>必做任务</h2>
        <p>
          {{ stats.completed }} / {{ stats.required }} ·
          {{ stats.percent === null ? "暂无计划" : stats.percent + "%" }}
        </p>
      </article>
      <article v-for="course in courses" :key="course.id" class="ep-card">
        <h2>{{ course.name }}</h2>
        <p>
          最近演示测评 ·
          {{ demoAttempts[course.id]?.measuredScore ?? "未测量" }}
        </p>
      </article>
    </div>
    <div v-else class="ep-grid">
      <p v-if="!items.length && !loading && !error">暂无学习记录。</p>
      <article v-for="item in items" :key="item.courseId" class="ep-card">
        <h2>
          {{
            courses.find((course) => course.id === item.courseId)?.name ??
            "课程进度"
          }}
        </h2>
        <p>
          必做任务 {{ item.completedRequiredTaskCount }} /
          {{ item.requiredTaskCount }}
        </p>
        <p>
          学习完成率
          {{
            item.completionPercent === null
              ? "暂无可计算任务"
              : item.completionPercent + "%"
          }}
        </p>
        <p>最近有效测量均分 {{ item.meanMeasuredScore ?? "未测量" }}</p>
        <p>最近自评均分 {{ item.meanSelfAssessment ?? "未自评" }}</p>
      </article>
    </div>
  </section>
</template>
