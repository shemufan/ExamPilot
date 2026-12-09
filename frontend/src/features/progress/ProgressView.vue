<script setup lang="ts">
import { Aim, CircleCheck, DataAnalysis, Timer } from "@element-plus/icons-vue";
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
const ready = ref(mockEnabled);
const display = computed(() =>
  mockEnabled
    ? courses.value.map((course) => {
        const tasks = currentTasks.value.filter(
          (task) => task.courseId === course.id,
        );
        const stats = taskStats(tasks);
        const minutes = (done?: boolean) =>
          Math.round(
            tasks
              .filter((task) => done === undefined || task.done === done)
              .reduce(
                (total, task) =>
                  total +
                  (Date.parse(task.end) - Date.parse(task.start)) / 60000,
                0,
              ),
          );
        return {
          courseId: course.id,
          requiredTaskCount: stats.required,
          completedRequiredTaskCount: stats.completed,
          completionPercent: stats.percent,
          scheduledMinutes: minutes(),
          completedTaskMinutes: minutes(true),
          remainingMinutes: minutes(false),
          meanMeasuredScore: demoAttempts[course.id]?.measuredScore ?? null,
          meanSelfAssessment: null,
          measuredKnowledgePointCount: 0,
          totalKnowledgePointCount: 0,
        };
      })
    : items.value,
);
const totals = computed(() => {
  const required = display.value.reduce(
    (sum, row) => sum + row.requiredTaskCount,
    0,
  );
  const completed = display.value.reduce(
    (sum, row) => sum + row.completedRequiredTaskCount,
    0,
  );
  return [
    { title: "必做任务", value: required, icon: Aim },
    { title: "已完成必做任务", value: completed, icon: CircleCheck },
    {
      title: "必做完成率",
      value: required ? Math.round((completed / required) * 100) + "%" : "—",
      icon: DataAnalysis,
    },
    {
      title: "剩余计划时间（分钟）",
      value: display.value.reduce((sum, row) => sum + row.remainingMinutes, 0),
      icon: Timer,
    },
  ];
});
const chartScale = computed(() =>
  Math.max(1, ...display.value.map((item) => item.scheduledMinutes)),
);
function courseName(id: string) {
  return courses.value.find((course) => course.id === id)?.name ?? "课程进度";
}
async function load() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    items.value = (
      await apiClient.get<Schema["ProgressResponse"]>("/progress")
    ).items;
    ready.value = true;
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
    <header class="ep-page-head">
      <div>
        <div class="eyebrow">LEARNING ANALYTICS</div>
        <h1 id="progress-title">学习进度</h1>
        <p class="intro">查看各课程的计划完成率、测量结果与自评记录。</p>
      </div>
      <RouterLink class="ep-button" to="/plan">打开复习计划</RouterLink>
    </header>
    <p v-if="loading" class="ep-banner" role="status">正在加载学习进度…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="load">重试</button>
    </p>
    <div v-if="ready" class="ep-stat-grid">
      <article
        v-for="stat in totals"
        :key="stat.title"
        class="ep-card progress-stat"
      >
        <span class="ep-metric-icon"
          ><component :is="stat.icon" aria-hidden="true"
        /></span>
        <div>
          <div class="ep-stat-value">{{ stat.value }}</div>
          <span class="ep-stat-label">{{ stat.title }}</span>
        </div>
      </article>
    </div>
    <p v-if="ready && !display.length" class="ep-empty">
      暂无学习记录。添加课程后可在此查看复习进度。
    </p>
    <div v-if="display.length" class="progress-layout">
      <article class="ep-card chart-panel">
        <header class="ep-card-head">
          <div>
            <div class="ep-kicker">STUDY TIME</div>
            <h2>课程复习计划时长</h2>
          </div>
          <span class="chart-legend"><i></i>已完成 <i></i>已排定</span>
        </header>
        <p v-if="!display.some((row) => row.scheduledMinutes)" class="ep-empty">
          确认复习计划后可查看课程的计划与完成时长。
        </p>
        <ul v-else class="ep-list bar-chart">
          <li v-for="row in display" :key="row.courseId">
            <div
              class="bar-pair"
              role="img"
              :aria-label="
                courseName(row.courseId) +
                ' 已完成 ' +
                row.completedTaskMinutes +
                ' 分钟，已排定 ' +
                row.scheduledMinutes +
                ' 分钟'
              "
            >
              <span
                :style="{
                  height: (row.completedTaskMinutes / chartScale) * 100 + '%',
                }"
                ><small>{{ row.completedTaskMinutes }}</small></span
              >
              <span
                :style="{
                  height: (row.scheduledMinutes / chartScale) * 100 + '%',
                }"
                ><small>{{ row.scheduledMinutes }}</small></span
              >
            </div>
            <strong>{{ courseName(row.courseId) }}</strong>
          </li>
        </ul>
      </article>
      <article class="ep-card">
        <div class="ep-kicker">COURSE PROGRESS</div>
        <h2>必做任务完成情况</h2>
        <ul class="ep-list">
          <li v-for="row in display" :key="row.courseId" class="ep-row-card">
            <div class="ep-card-head">
              <strong>{{ courseName(row.courseId) }}</strong
              ><span
                >{{ row.completedRequiredTaskCount }} /
                {{ row.requiredTaskCount }}</span
              >
            </div>
            <progress
              v-if="row.completionPercent !== null"
              class="ep-meter"
              :aria-label="courseName(row.courseId) + '必做任务完成率'"
              :value="row.completionPercent"
              max="100"
            />
            <small v-else class="ep-muted">暂无必做任务</small>
          </li>
        </ul>
        <p class="ep-banner">完成率按必做任务计算，按需诊断单独记录。</p>
      </article>
    </div>
    <div class="ep-grid progress-courses">
      <article
        v-for="item in display"
        :key="item.courseId"
        class="ep-card progress-course"
      >
        <header class="ep-card-head">
          <h2>
            {{
              courses.find((course) => course.id === item.courseId)?.name ??
              "课程进度"
            }}
          </h2>
          <span class="ep-badge">{{
            item.completionPercent === null
              ? "暂无必做任务"
              : item.completionPercent + "% 已完成"
          }}</span>
        </header>
        <p class="ep-muted">
          必做任务 {{ item.completedRequiredTaskCount }} /
          {{ item.requiredTaskCount }} · 排定 {{ item.scheduledMinutes }} 分钟
        </p>
        <progress
          v-if="item.completionPercent !== null"
          class="ep-meter"
          aria-label="本课程必做任务完成率"
          :value="item.completionPercent"
          max="100"
        />
        <dl class="ep-row-card progress-details">
          <dt>{{ mockEnabled ? "最近演示测评" : "知识点测量均分" }}</dt>
          <dd>{{ item.meanMeasuredScore ?? "未测量" }}</dd>
          <template v-if="!mockEnabled">
            <dt>知识点自评均分</dt>
            <dd>{{ item.meanSelfAssessment ?? "未自评" }}</dd>
            <dt>已测量知识点</dt>
            <dd>
              {{ item.measuredKnowledgePointCount }} /
              {{ item.totalKnowledgePointCount }}
            </dd>
          </template>
        </dl>
      </article>
    </div>
  </section>
</template>

<style scoped>
.progress-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.85fr) minmax(250px, 1fr);
  gap: 14px;
  margin-bottom: 14px;
  align-items: stretch;
}
.progress-layout .ep-card {
  margin: 0;
}
.chart-panel {
  min-height: 260px;
}
.chart-legend {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
  font-size: 11px;
}
.chart-legend i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  background: var(--accent-fill);
}
.chart-legend i:nth-of-type(2) {
  background: var(--soft-line);
}
.bar-chart {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(75px, 1fr));
  align-items: end;
  gap: 14px;
  margin: 22px 0 5px;
  padding-inline: 10px;
}
.bar-chart li {
  display: grid;
  justify-items: center;
  gap: 8px;
  text-align: center;
}
.bar-pair {
  height: 145px;
  min-width: 70px;
  display: flex;
  align-items: end;
  justify-content: center;
  gap: 10px;
  border-bottom: 1px solid var(--line);
}
.bar-pair span {
  width: 23px;
  position: relative;
  border-radius: 4px 4px 0 0;
  background: var(--accent-fill);
}
.bar-pair span:nth-child(2) {
  background: var(--soft-line);
}
.bar-pair small {
  position: absolute;
  inset: auto 0 calc(100% + 2px);
  font-size: 10px;
  color: var(--muted);
}
.progress-courses {
  align-items: stretch;
}
@media (max-width: 900px) {
  .progress-layout {
    grid-template-columns: 1fr;
  }
}
.progress-stat {
  display: flex;
  gap: 10px;
  align-items: center;
}
.progress-course {
  border-top: 3px solid var(--soft-line);
}
.progress-details {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px;
}
.progress-details dt {
  color: var(--muted);
}
.progress-details dd {
  margin: 0;
  font-weight: 650;
}
</style>
