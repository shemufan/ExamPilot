<script setup lang="ts">
import { Calendar, Collection, Plus } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import type { components } from "../../types/api.generated";
import { daysToExam, useCourses, type Course } from "../../workspace/courses";
import {
  confirmDeleteCourse,
  createCourse,
  previewDeleteCourse,
  updateCourse,
} from "./api";

type Schema = components["schemas"];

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

const createDialog = ref<HTMLDialogElement | null>(null);
const examTimeline = computed(() =>
  courses.value
    .filter((course) => course.examAt)
    .slice()
    .sort((a, b) => Date.parse(a.examAt ?? "") - Date.parse(b.examAt ?? "")),
);
const name = ref("");
const description = ref("");
const exam = ref("");
const priority = ref(3);
const createKey = ref(crypto.randomUUID());

const editingId = ref("");
const editName = ref("");
const editDescription = ref("");
const editExam = ref("");
const editPriority = ref(3);
const editRevision = ref(1);

const deletePreview = ref<Schema["DeletePreview"] | null>(null);
const deleteKey = ref("");
const busy = ref(false);
const actionError = ref("");
const actionNotice = ref("");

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

function toIsoExam(localValue: string): string | null {
  if (!localValue) return null;
  if (/(?:[+-]\d{2}:\d{2}|Z)$/.test(localValue)) return localValue;
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(localValue)) {
    return `${localValue}:00+08:00`;
  }
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(localValue)) {
    return `${localValue}+08:00`;
  }
  return localValue;
}

function toLocalInput(examAt: string | null) {
  if (!examAt) return "";
  return formatExamAt(examAt).replace(" ", "T");
}

function formatError(cause: unknown, fallback: string) {
  if (cause instanceof ApiError) return `${cause.code} · ${cause.message}`;
  return cause instanceof Error ? cause.message : fallback;
}

async function add() {
  if (mockEnabled) {
    addExample(name.value, exam.value);
    name.value = "";
    exam.value = "";
    createDialog.value?.close();
    return;
  }
  if (busy.value || !name.value.trim()) return;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const created = await createCourse({
      name: name.value.trim(),
      description: description.value.trim(),
      examAt: toIsoExam(exam.value),
      priority: Number(priority.value),
      idempotencyKey: createKey.value,
    });
    name.value = "";
    description.value = "";
    exam.value = "";
    priority.value = 3;
    createKey.value = crypto.randomUUID();
    await refresh();
    select(created.id);
    actionNotice.value = `已创建课程「${created.name}」。`;
    createDialog.value?.close();
  } catch (cause) {
    actionError.value = formatError(cause, "创建课程失败。");
  } finally {
    busy.value = false;
  }
}

function startEdit(course: Course) {
  editingId.value = course.id;
  editName.value = course.name;
  editDescription.value = course.description;
  editExam.value = toLocalInput(course.examAt);
  editPriority.value = course.priority;
  editRevision.value = course.revision;
  actionError.value = "";
  actionNotice.value = "";
}

async function saveEdit() {
  if (busy.value || !editingId.value || !editName.value.trim()) return;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const res = await updateCourse(editingId.value, {
      revision: editRevision.value,
      name: editName.value.trim(),
      description: editDescription.value.trim(),
      examAt: toIsoExam(editExam.value),
      priority: Number(editPriority.value),
    });
    editingId.value = "";
    await refresh();
    actionNotice.value = res.planImpact.reviewSuggested
      ? `课程「${res.course.name}」已更新；计划受影响：${res.planImpact.reasons.join("；")}`
      : `课程「${res.course.name}」已更新。`;
  } catch (cause) {
    actionError.value = formatError(cause, "更新课程失败。");
  } finally {
    busy.value = false;
  }
}

async function requestDeletePreview(courseId: string) {
  if (busy.value) return;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    deletePreview.value = await previewDeleteCourse(courseId);
    deleteKey.value = crypto.randomUUID();
  } catch (cause) {
    actionError.value = formatError(cause, "无法获取删除影响预览。");
  } finally {
    busy.value = false;
  }
}

async function executeDelete() {
  if (busy.value || !deletePreview.value) return;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const res = await confirmDeleteCourse(
      deletePreview.value.resourceId,
      deletePreview.value.deleteToken,
      deleteKey.value,
    );
    deletePreview.value = null;
    await refresh();
    actionNotice.value = `课程已删除（受影响任务 ${res.counts.affectedTasks} 项）。`;
  } catch (cause) {
    actionError.value = formatError(cause, "删除课程失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="course-title">
    <header class="ep-page-head">
      <div>
        <div class="eyebrow">COURSES &amp; EXAMS</div>
        <h1 id="course-title">课程与考试</h1>
        <p class="intro">管理考试日期和优先级，选择接下来要复习的课程。</p>
      </div>
      <button
        class="primary"
        type="button"
        aria-haspopup="dialog"
        @click="
          actionError = '';
          createDialog?.showModal();
        "
      >
        <Plus class="ep-icon" aria-hidden="true" />添加课程
      </button>
    </header>
    <p v-if="loading" role="status">正在加载课程…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>
    <p v-if="actionError" class="ep-error" role="alert">{{ actionError }}</p>
    <p v-if="actionNotice" role="status">{{ actionNotice }}</p>
    <p v-if="!loading && !error && !courses.length" class="ep-empty">
      还没有课程。添加后即可为它整理资料和复习计划。
    </p>

    <article v-if="deletePreview" class="ep-card ep-fields" role="alert">
      <h2>确认删除课程影响预览</h2>
      <p>
        将清理资料 {{ deletePreview.counts.materials }} 份、知识点
        {{ deletePreview.counts.knowledgePoints }} 个、测评
        {{ deletePreview.counts.assessments }} 次，影响计划任务
        {{ deletePreview.counts.affectedTasks }} 项（不会自动新建计划版本）。
      </p>
      <ul v-if="deletePreview.warnings.length" class="ep-list">
        <li v-for="warning in deletePreview.warnings" :key="warning">
          {{ warning }}
        </li>
      </ul>
      <div class="ep-actions">
        <button
          class="primary"
          type="button"
          :disabled="busy"
          @click="executeDelete"
        >
          确认删除
        </button>
        <button type="button" :disabled="busy" @click="deletePreview = null">
          取消
        </button>
      </div>
    </article>

    <div class="ep-grid course-grid">
      <article
        v-for="course in courses"
        :key="course.id"
        class="ep-card course-card"
        :data-current="selected?.id === course.id"
      >
        <template v-if="editingId === course.id && !mockEnabled">
          <form class="ep-fields" @submit.prevent="saveEdit">
            <h2>编辑课程（r{{ editRevision }}）</h2>
            <label
              >课程名称<input v-model="editName" maxlength="120" required
            /></label>
            <label
              >课程说明<textarea
                v-model="editDescription"
                rows="2"
                maxlength="2000"
              />
            </label>
            <label
              >考试时间（北京时间）<input
                v-model="editExam"
                type="datetime-local"
            /></label>
            <label
              >优先级（1–5）<input
                v-model.number="editPriority"
                type="number"
                min="1"
                max="5"
                required
            /></label>
            <div class="ep-actions">
              <button class="primary" type="submit" :disabled="busy">
                保存修改
              </button>
              <button type="button" :disabled="busy" @click="editingId = ''">
                取消
              </button>
            </div>
          </form>
        </template>
        <template v-else>
          <header class="ep-card-head">
            <span class="ep-metric-icon"><Collection aria-hidden="true" /></span
            ><span
              v-if="selected?.id === course.id"
              class="ep-badge"
              data-state="ready"
              >当前课程</span
            >
          </header>
          <h2>{{ course.name }}</h2>
          <p class="ep-muted">{{ course.description || "暂无课程说明。" }}</p>
          <div class="course-metrics">
            <div>
              <small>考试倒计时</small
              ><strong v-if="course.examAt">{{
                daysToExam(course.examAt) < 0
                  ? "已结束"
                  : daysToExam(course.examAt) + " 天"
              }}</strong
              ><strong v-else>待定</strong>
            </div>
            <div>
              <small>复习优先级</small
              ><strong>{{ course.priority }} / 5</strong>
            </div>
          </div>
          <div class="course-exam ep-row">
            <Calendar aria-hidden="true" class="ep-icon" />
            <div>
              <small>考试时间</small
              ><strong>{{ formatExamAt(course.examAt) }}</strong>
            </div>
          </div>
          <div class="ep-actions course-actions">
            <RouterLink
              class="ep-button"
              to="/materials"
              @click="select(course.id)"
              >课程资料</RouterLink
            >
            <RouterLink
              class="ep-button"
              to="/assessment"
              @click="select(course.id)"
              >诊断测评</RouterLink
            >
            <button
              type="button"
              :aria-pressed="selected?.id === course.id"
              @click="select(course.id)"
            >
              设为当前课程
            </button>
            <button
              v-if="!mockEnabled"
              type="button"
              :disabled="busy"
              @click="startEdit(course)"
            >
              编辑
            </button>
            <button
              v-if="!mockEnabled"
              type="button"
              :disabled="busy"
              @click="requestDeletePreview(course.id)"
            >
              删除
            </button>
          </div>
        </template>
      </article>
      <button
        type="button"
        class="ep-card course-new"
        aria-haspopup="dialog"
        @click="
          actionError = '';
          createDialog?.showModal();
        "
      >
        <span class="ep-metric-icon"><Plus aria-hidden="true" /></span
        ><strong>添加新课程</strong><small>新建课程与考试安排</small>
      </button>
    </div>
    <div class="ep-grid course-bottom">
      <article class="ep-card">
        <div class="ep-kicker">TIMELINE</div>
        <h2>考试时间线</h2>
        <p v-if="!examTimeline.length" class="ep-empty">暂无考试日期。</p>
        <ol v-else class="ep-list">
          <li
            v-for="course in examTimeline"
            :key="course.id"
            class="course-time-row"
          >
            <span class="ep-metric-icon"><Calendar aria-hidden="true" /></span>
            <div>
              <strong>{{ course.name }}</strong
              ><small>{{ formatExamAt(course.examAt) }}</small>
            </div>
            <span
              v-if="course.examAt && daysToExam(course.examAt) >= 0"
              class="ep-badge"
              >{{ daysToExam(course.examAt) }} 天</span
            >
            <span v-else class="ep-badge">已结束</span>
          </li>
        </ol>
      </article>
      <article class="ep-card">
        <div class="ep-kicker">STUDY PRIORITY</div>
        <h2>复习安排</h2>
        <p class="ep-muted">
          {{
            examDays === null
              ? "设置考试日期后可使用考前提醒。"
              : "最近考试还有 " +
                examDays +
                " 天。计划会考虑课程优先级和可用时间。"
          }}
        </p>
        <div class="ep-actions">
          <RouterLink class="ep-button" to="/plan">打开复习日历</RouterLink
          ><RouterLink class="ep-button" to="/availability"
            >配置可用时间</RouterLink
          >
        </div>
      </article>
    </div>
    <dialog
      ref="createDialog"
      class="ep-dialog"
      aria-labelledby="course-create-title"
      @close="actionError = ''"
      @click.self="createDialog?.close()"
    >
      <form id="create-course" class="ep-fields" @submit.prevent="add">
        <h2 id="course-create-title">
          {{ mockEnabled ? "添加演示课程" : "创建课程" }}
        </h2>
        <p v-if="actionError" class="ep-error" role="alert">
          {{ actionError }}
        </p>
        <label>课程名称<input v-model="name" maxlength="120" required /></label>
        <label v-if="!mockEnabled"
          >课程说明（可选）<textarea
            v-model="description"
            rows="2"
            maxlength="2000"
          />
        </label>
        <label
          >考试时间（北京时间）<input v-model="exam" type="datetime-local"
        /></label>
        <label v-if="!mockEnabled"
          >优先级（1–5）<input
            v-model.number="priority"
            type="number"
            min="1"
            max="5"
            required
        /></label>
        <div class="ep-actions">
          <button type="button" :disabled="busy" @click="createDialog?.close()">
            取消</button
          ><button
            type="submit"
            class="primary"
            :disabled="busy || !name.trim()"
          >
            {{ busy ? "正在提交…" : "添加课程" }}
          </button>
        </div>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.course-card {
  border-top: 3px solid var(--soft-line);
}
.course-card[data-current="true"] {
  border-top-color: var(--accent);
}
.course-card h2 {
  font-size: 19px;
  margin-top: 10px;
}
.course-exam {
  padding-block: 8px;
  border-block: 1px solid var(--line);
  color: var(--muted);
}
#create-course {
  padding: 20px;
}
.course-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: stretch;
}
.course-bottom {
  grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr);
}
.course-metrics {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 13px 0;
}
.course-metrics > div {
  border-radius: 7px;
  padding: 8px 10px;
  background: var(--surface-alt);
}
.course-metrics small,
.course-exam small,
.course-time-row small {
  display: block;
  color: var(--muted);
}
.course-actions {
  margin-top: 12px;
}
.course-time-row {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 10px;
  align-items: center;
  padding-block: 7px;
  border-bottom: 1px solid var(--line);
}
.course-grid .course-new {
  min-height: 206px;
  width: 100%;
  display: grid;
  align-content: center;
  justify-items: center;
  gap: 5px;
  border-style: dashed;
}
.course-new small {
  color: var(--muted);
}
@media (max-width: 1150px) {
  .course-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 730px) {
  .course-grid,
  .course-bottom {
    grid-template-columns: 1fr;
  }
}
</style>
