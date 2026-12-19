<script setup lang="ts">
import { Aim, CircleCheck, DataAnalysis, Timer } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { apiClient, mockEnabled } from "../../api";
import { demoAttempts } from "../assessment/demo";
import { getCurrentPlan } from "../plan/api";
import { taskReading } from "../../workspace/studyLinks";
import { currentTasks, taskStats } from "../plan/demo";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";

type Schema = components["schemas"];
import { useMemory, dateLabel, resultLink } from "../assessment/memory";
const { courses, refresh } = useCourses();
const items = ref<Schema["CourseProgress"][]>([]);
const plan = ref<Schema["PlanVersion"] | null>(null);
const { rows: memories, error: memoryError } = useMemory(
  () => plan.value,
  () => courses.value.map((c) => c.id),
);
function nextTask(id: string) {
  const tasks =
    plan.value?.tasks
      .filter(
        (t) =>
          t.courseId === id &&
          t.kind !== "optional_diagnostic" &&
          t.status !== "completed" &&
          t.required,
      )
      .sort((a, b) => Date.parse(a.startAt) - Date.parse(b.startAt)) ?? [];
  const blocked = tasks.find((t) => t.executionState !== "valid");
  const task = blocked ?? tasks[0];
  if (!task) return;
  return {
    label: blocked
      ? "查看计划变更"
      : task.status === "in_progress"
        ? "继续复习"
        : "查看下一项",
    to: taskReading(task, plan.value?.id) ?? {
      path: "/plan",
      query: { task: task.taskKey },
    },
  };
}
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
function courseCode(id: string) {
  if (/^[a-z0-9]{2,4}$/i.test(id)) return id.toUpperCase();
  return courseName(id).trim().slice(0, 2).toUpperCase();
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
    void getCurrentPlan()
      .then((res) => (plan.value = res.plan))
      .catch(() => {
        plan.value = null;
      });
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
        <h1 id="progress-title">学习进度</h1>
      </div>
      <RouterLink class="ep-button tone-teal" to="/plan"
        >打开复习计划</RouterLink
      >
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
    <p v-if="ready && !display.length" class="ep-empty">暂无学习记录</p>
    <div v-if="display.length" class="progress-layout">
      <article class="ep-card chart-panel">
        <header class="ep-card-head">
          <h2>课程复习时长</h2>
          <span class="chart-legend"><i></i>已完成 <i></i>已排定</span>
        </header>
        <p v-if="!display.some((row) => row.scheduledMinutes)" class="ep-empty">
          暂无排定复习时长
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
        <h2>必做任务完成情况</h2>
        <ul class="ep-list progress-mastery-list ep-scroll-list">
          <li
            v-for="(row, index) in display"
            :key="row.courseId"
            class="progress-mastery-row"
            :data-alt="index % 2 === 1"
          >
            <span class="progress-code" :data-alt="index % 2 === 1">{{
              courseCode(row.courseId)
            }}</span>
            <div>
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
            </div>
          </li>
        </ul>
      </article>
    </div>
    <article v-if="!mockEnabled && ready" class="ep-card memory">
      <header class="ep-card-head">
        <h2>记忆状态</h2>
        <small>按最近有效测验、样本量和经过时间估算，仅供参考</small
        ><RouterLink class="ep-button ep-btn-sm" to="/plan"
          >查看复习计划</RouterLink
        >
      </header>
      <p v-if="memoryError" role="alert">{{ memoryError }}</p>
      <p v-else-if="!memories.length" class="ep-empty">
        提交测验后，可在这里查看各知识点的复习建议。
      </p>
      <div v-if="memories.length" class="memtable">
        <table>
          <thead>
            <tr>
              <th>知识点</th>
              <th>所属课程</th>
              <th>预计记忆保持率</th>
              <th>最近测验</th>
              <th>当前复习日</th>
              <th>建议复习日</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in memories" :key="m.id">
              <td>{{ m.title }}</td>
              <td>{{ courseName(m.course) }}</td>
              <td>
                <progress
                  max="100"
                  :value="m.estimated"
                  :class="{ weak: m.estimated < 60 }"
                />
                {{ m.estimated }}%
              </td>
              <td>
                {{ m.correct }} / {{ m.total }}
                <RouterLink v-if="m.paper" :to="resultLink(m.course, m.paper)"
                  >查看解析</RouterLink
                >
              </td>
              <td>
                {{ m.task ? dateLabel(Date.parse(m.task.startAt)) : "未安排" }}
              </td>
              <td>
                {{ dateLabel(m.due) }}
                <span v-if="m.suggest" class="ep-badge">待核对</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>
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
        <div class="ep-actions">
          <RouterLink
            v-if="nextTask(item.courseId)"
            class="ep-button ep-btn-sm tone-teal"
            :to="nextTask(item.courseId)!.to"
            >{{ nextTask(item.courseId)!.label }}</RouterLink
          >
          <RouterLink
            v-if="
              item.requiredTaskCount &&
              item.requiredTaskCount === item.completedRequiredTaskCount
            "
            class="ep-button ep-btn-sm"
            :to="{
              path: '/learning',
              query: { course: item.courseId, mode: 'fragment', view: 'notes' },
            }"
            >回顾笔记</RouterLink
          >
          <RouterLink
            v-if="!mockEnabled && item.meanMeasuredScore !== null"
            class="ep-button ep-btn-sm"
            :to="{
              path: '/assessment',
              query: { course: item.courseId, filter: 'weak' },
              hash: '#mastery',
            }"
            >查看薄弱项</RouterLink
          >
          <RouterLink
            class="ep-button ep-btn-sm"
            :to="{
              path: '/assessment',
              query: {
                course: item.courseId,
                kind: item.meanMeasuredScore === null ? undefined : 'retest',
              },
            }"
            >{{
              item.meanMeasuredScore === null ? "按需诊断" : "去复测"
            }}</RouterLink
          >
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.memtable {
  overflow: auto;
  max-height: 330px;
  margin-top: 14px;
}
.memtable table {
  border-collapse: collapse;
  width: 100%;
  text-align: left;
  white-space: nowrap;
}
.memtable td,
.memtable th {
  padding: 12px;
  border-bottom: 1px solid var(--line);
}
.memtable th {
  background: var(--surface-alt);
  position: sticky;
  top: 0;
}
.memtable progress {
  width: 90px;
  accent-color: var(--accent);
  margin-right: 8px;
}
.memtable .weak {
  accent-color: #d88c27;
}

.progress-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(270px, 0.65fr);
  gap: 18px;
  margin-bottom: 20px;
  align-items: stretch;
}
.progress-layout .ep-card {
  margin: 0;
}
.chart-panel {
  min-height: 280px;
}
.chart-legend {
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--muted);
  font-size: var(--text-caption);
}
.chart-legend i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  background: var(--accent-fill);
}
.chart-legend i:nth-of-type(2) {
  background: var(--line);
}
.bar-chart {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(75px, 1fr));
  align-items: end;
  gap: var(--space-4);
  margin: var(--space-6) 0 8px;
  padding: 16px 14px 4px;
  background: repeating-linear-gradient(
    to top,
    var(--line-soft) 0,
    var(--line-soft) 1px,
    transparent 1px,
    transparent 42px
  );
}
.bar-chart li {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  text-align: center;
}
.bar-pair {
  height: 160px;
  min-width: 64px;
  display: flex;
  align-items: end;
  justify-content: center;
  gap: var(--space-2);
  border-bottom: 1px solid var(--line);
}
.bar-pair span {
  width: 16px;
  min-height: 6px;
  position: relative;
  border-radius: 4px 4px 1px 1px;
  background: var(--accent-fill);
}
.bar-pair span:nth-child(2) {
  background: var(--line);
}
.bar-pair small {
  position: absolute;
  inset: auto -6px calc(100% + 3px);
  font-size: var(--text-caption);
  color: var(--muted);
}
.progress-mastery-list {
  gap: 14px;
  margin-top: 14px;
}
.progress-mastery-row {
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr);
  align-items: center;
  gap: var(--space-3);
}
.progress-code {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-control);
  display: grid;
  place-items: center;
  font-size: var(--text-caption);
  font-weight: 650;
  letter-spacing: 0.04em;
  color: var(--accent);
  background: var(--soft);
  border: 1px solid var(--soft-line);
}
.progress-code[data-alt="true"] {
  color: var(--accent-alt);
  background: color-mix(in srgb, var(--accent-alt) 10%, var(--surface));
  border-color: color-mix(in srgb, var(--accent-alt) 24%, var(--line));
}
.progress-mastery-row .ep-meter::-webkit-progress-value {
  background: var(--accent-fill);
}
.progress-mastery-row[data-alt="true"] .ep-meter::-webkit-progress-value {
  background: var(--accent-alt);
}
.progress-callout {
  margin: 16px 0 0;
  padding: 11px 12px;
  border-radius: var(--radius-control);
  background: var(--warning-soft);
  color: var(--warning);
  font-size: var(--text-caption);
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
  gap: var(--space-3);
  align-items: center;
  min-height: 88px;
  font-variant-numeric: tabular-nums;
}
.progress-course {
  display: grid;
  gap: 10px;
}
.progress-details {
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
  font-variant-numeric: tabular-nums;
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
