<script setup lang="ts">
import { onMounted, ref } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import type { components } from "../../types/api.generated";
import { useCourses, type Course } from "../../workspace/courses";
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
  if (/(?:Z|[+-]\d{2}:\d{2})$/.test(localValue)) return localValue;
  return `${localValue.slice(0, 16)}:00+08:00`;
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
    <h1 id="course-title">课程与考试</h1>
    <p class="intro">切换当前课程，管理课程信息、考试安排与倒计时。</p>
    <p v-if="loading" role="status">正在加载课程…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button type="button" @click="refresh">重试</button>
    </p>
    <p v-if="actionError" class="ep-error" role="alert">{{ actionError }}</p>
    <p v-if="actionNotice" role="status">{{ actionNotice }}</p>
    <p v-if="!loading && !error && !courses.length">暂无课程。</p>
    <p v-if="examDays !== null">最近考试还有 {{ examDays }} 天</p>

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

    <div class="ep-grid">
      <article v-for="course in courses" :key="course.id" class="ep-card">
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
          <h2>{{ course.name }}</h2>
          <p>{{ course.description || "暂无课程说明。" }}</p>
          <p>
            {{ formatExamAt(course.examAt) }}
            · 优先级 {{ course.priority }}
          </p>
          <div class="ep-actions">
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
      <form class="ep-card ep-fields" @submit.prevent="add">
        <h2>{{ mockEnabled ? "添加演示课程" : "创建课程" }}</h2>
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
        <button type="submit" class="primary" :disabled="busy || !name.trim()">
          {{ busy ? "正在提交…" : "添加课程" }}
        </button>
      </form>
    </div>
  </section>
</template>
