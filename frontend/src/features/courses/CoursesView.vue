<script setup lang="ts">
import { onMounted, ref } from "vue";
import { mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
const {
  courses,
  selected,
  select,
  refresh,
  addExample,
  loading,
  error,
  examDays,
} = useCourses();
const name = ref("");
const exam = ref("");
onMounted(refresh);
function formatExamAt(examAt: string | null) {
  if (!examAt) return "待设考试时间";
  const date = new Date(examAt);
  if (Number.isNaN(date.getTime())) return examAt;
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}
function add() {
  addExample(name.value, exam.value);
  name.value = "";
  exam.value = "";
}
</script>

<template>
  <section aria-labelledby="course-title">
    <h1 id="course-title">课程与考试</h1>
    <p class="intro">切换当前课程，查看考试安排与倒计时。</p>
    <p v-if="loading" role="status">正在加载课程…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>
    <p v-if="!loading && !error && !courses.length">暂无课程。</p>
    <p v-if="examDays !== null">最近考试还有 {{ examDays }} 天</p>
    <div class="ep-grid">
      <article v-for="course in courses" :key="course.id" class="ep-card">
        <h2>{{ course.name }}</h2>
        <p>{{ course.description }}</p>
        <p>
          {{ formatExamAt(course.examAt) }}
          · 优先级 {{ course.priority }}
        </p>
        <button
          type="button"
          :aria-pressed="selected?.id === course.id"
          @click="select(course.id)"
        >
          设为当前课程
        </button>
      </article>
      <form v-if="mockEnabled" class="ep-card ep-fields" @submit.prevent="add">
        <h2>添加演示课程</h2>
        <label>课程名称<input v-model="name" maxlength="80" required /></label>
        <label
          >考试时间（北京时间）<input v-model="exam" type="datetime-local"
        /></label>
        <button type="submit" class="primary" :disabled="!name.trim()">
          添加课程
        </button>
      </form>
    </div>
  </section>
</template>
