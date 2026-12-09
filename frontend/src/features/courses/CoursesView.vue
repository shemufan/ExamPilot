<script setup lang="ts">
import { Calendar, Plus } from "@element-plus/icons-vue";
import { computed, onMounted, ref } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import type { components } from "../../types/api.generated";
import { daysToExam, useCourses, type Course } from "../../workspace/courses";
import {
  confirmDeleteCourse,
  createCourse,
  getCourse,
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
const planImpact = ref<Schema["PlanImpact"] | null>(null);
const busy = ref(false);
const actionError = ref("");
const actionNotice = ref("");

onMounted(refresh);

function courseCode(course: { id: string; name: string }) {
  if (/^[a-z0-9]{2,4}$/i.test(course.id)) return course.id.toUpperCase();
  return course.name.trim().slice(0, 2).toUpperCase();
}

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
  const match = localValue.match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/);
  if (match) return `${match[1]}:00+08:00`;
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

async function startEdit(course: Course) {
  editingId.value = course.id;
  editName.value = course.name;
  editDescription.value = course.description;
  editExam.value = toLocalInput(course.examAt);
  editPriority.value = course.priority;
  editRevision.value = course.revision;
  actionError.value = "";
  actionNotice.value = "";
  if (mockEnabled) return;
  try {
    const latest = await getCourse(course.id);
    if (editingId.value !== course.id) return;
    editName.value = latest.name;
    editDescription.value = latest.description;
    editExam.value = toLocalInput(latest.examAt);
    editPriority.value = latest.priority;
    editRevision.value = latest.revision;
  } catch {
    /* 保留列表中已有字段继续编辑，提交时仍受 revision 乐观锁校验。 */
  }
}

async function saveEdit() {
  if (busy.value || !editingId.value || !editName.value.trim()) return;
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  planImpact.value = null;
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
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
    actionNotice.value = `课程「${res.course.name}」已更新。`;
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
  planImpact.value = null;
  try {
    const res = await confirmDeleteCourse(
      deletePreview.value.resourceId,
      deletePreview.value.deleteToken,
      deleteKey.value,
    );
    deletePreview.value = null;
    await refresh();
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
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
    <div v-if="planImpact?.reviewSuggested" class="ep-banner" role="status">
      <div>
        <strong
          >当前正式计划受影响（{{
            planImpact.affectedTaskKeys.length
          }}
          项任务），建议重规划：</strong
        >
        <span v-if="planImpact.reasons.length">{{
          planImpact.reasons.join("；")
        }}</span>
      </div>
      <RouterLink class="ep-button" to="/plan">前往复习计划</RouterLink>
    </div>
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
        v-for="(course, index) in courses"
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
            <span class="course-logo" :data-alt="index % 2 === 1">{{
              courseCode(course)
            }}</span
            ><span
              v-if="selected?.id === course.id"
              class="ep-badge"
              data-state="ready"
              >当前课程</span
            >
          </header>
          <div class="course-title-block">
            <span class="course-eyebrow"
              >{{
                course.examAt
                  ? daysToExam(course.examAt) < 0
                    ? "考试已结束"
                    : daysToExam(course.examAt) + " 天后考试"
                  : "待定考试时间"
              }}
              · 优先级 {{ course.priority }}/5</span
            >
            <h2>{{ course.name }}</h2>
            <p class="ep-muted">{{ course.description || "暂无课程说明。" }}</p>
          </div>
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
          <div class="course-primary-actions">
            <RouterLink
              class="ep-button"
              to="/materials"
              @click="select(course.id)"
              >查看资料</RouterLink
            >
            <RouterLink
              class="ep-button"
              to="/assessment"
              @click="select(course.id)"
              >开始诊断</RouterLink
            >
          </div>
          <div class="ep-actions course-secondary-actions">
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
        <ol v-else class="ep-list course-timeline">
          <li
            v-for="(course, index) in examTimeline"
            :key="course.id"
            class="course-time-row"
          >
            <span class="timeline-marker" :data-alt="index % 2 === 1">{{
              index + 1
            }}</span>
            <div>
              <strong>{{ course.name }}</strong
              ><small>{{ formatExamAt(course.examAt) }}</small>
            </div>
            <em v-if="course.examAt && daysToExam(course.examAt) >= 0"
              >{{ daysToExam(course.examAt) }} 天</em
            >
            <span v-else class="ep-badge">已结束</span>
          </li>
        </ol>
      </article>
      <article class="ep-card">
        <header class="ep-card-head">
          <div>
            <div class="ep-kicker">CONSTRAINTS</div>
            <h2>联合规划约束</h2>
          </div>
          <RouterLink to="/availability">调整</RouterLink>
        </header>
        <dl class="constraint-list">
          <div>
            <dt>当前规划课程</dt>
            <dd>{{ courses.length }} 门</dd>
          </div>
          <div>
            <dt>最近考试倒计时</dt>
            <dd>{{ examDays === null ? "待设置" : examDays + " 天" }}</dd>
          </div>
          <div>
            <dt>日程冲突检查</dt>
            <dd class="constraint-ok">已开启</dd>
          </div>
        </dl>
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
  padding: 22px;
  display: flex;
  flex-direction: column;
  transition: border-color 0.16s ease;
}
.course-card:hover {
  border-color: var(--soft-line);
}
.course-card[data-current="true"] {
  border-color: var(--soft-line);
}
.course-logo {
  width: 44px;
  height: 44px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 750;
  letter-spacing: 0.04em;
  color: var(--accent);
  background: var(--soft);
  border: 1px solid var(--soft-line);
}
.course-logo[data-alt="true"] {
  color: var(--accent-alt);
  background: color-mix(in srgb, var(--accent-alt) 10%, var(--surface));
  border-color: color-mix(in srgb, var(--accent-alt) 24%, var(--line));
}
.course-title-block {
  margin: 16px 0 4px;
}
.course-eyebrow {
  display: block;
  color: var(--accent);
  font-size: 11px;
  font-weight: 650;
  letter-spacing: 0.02em;
}
.course-card h2 {
  font-size: 19px;
  margin: 5px 0 6px;
}
.course-title-block p {
  min-height: 36px;
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
}
.course-exam {
  margin-top: auto;
  padding: 11px 12px;
  border-radius: 9px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
  color: var(--muted);
}
.course-exam strong {
  color: var(--ink);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
#create-course {
  padding: 20px;
}
.course-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: stretch;
}
.course-bottom {
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.75fr);
  margin-top: 22px;
  align-items: stretch;
}
.course-metrics {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 12px 0;
}
.course-metrics > div {
  border-radius: 8px;
  padding: 9px 11px;
  background: var(--surface-alt);
}
.course-metrics strong {
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.course-metrics small,
.course-exam small,
.course-time-row small {
  display: block;
  font-size: 11px;
  color: var(--muted);
}
.course-primary-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 14px;
}
.course-secondary-actions {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--line-soft);
  gap: 4px;
}
.course-secondary-actions button {
  min-height: 28px;
  padding: 3px 9px;
  font-size: 12px;
  font-weight: 550;
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}
.course-secondary-actions button:hover:not(:disabled) {
  background: var(--surface-alt);
  border-color: transparent;
  color: var(--ink);
}
.course-secondary-actions button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
}
.course-timeline {
  gap: 0;
  margin-top: 14px;
}
.course-time-row {
  position: relative;
  min-height: 58px;
  display: grid;
  grid-template-columns: 30px 1fr auto;
  gap: 12px;
  align-items: center;
}
.course-time-row:not(:last-child)::after {
  content: "";
  position: absolute;
  left: 14.5px;
  top: 44px;
  bottom: -14px;
  width: 1px;
  background: var(--line);
}
.timeline-marker {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  font-size: 11px;
  font-weight: 750;
  z-index: 1;
  color: var(--accent);
  background: var(--soft);
  border: 1px solid var(--soft-line);
}
.timeline-marker[data-alt="true"] {
  color: var(--accent-alt);
  background: color-mix(in srgb, var(--accent-alt) 10%, var(--surface));
  border-color: color-mix(in srgb, var(--accent-alt) 24%, var(--line));
}
.course-time-row em {
  color: var(--accent);
  font-style: normal;
  font-size: 12px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.constraint-list {
  margin: 10px 0 16px;
  display: grid;
}
.constraint-list > div {
  min-height: 46px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  border-bottom: 1px solid var(--line-soft);
}
.constraint-list > div:last-child {
  border-bottom: 0;
}
.constraint-list dt {
  color: var(--muted);
  font-size: 12.5px;
}
.constraint-list dd {
  margin: 0;
  font-size: 12.5px;
  font-weight: 650;
}
.constraint-ok {
  color: var(--positive);
}
.course-grid .course-new {
  min-height: 290px;
  width: 100%;
  display: grid;
  align-content: center;
  justify-items: center;
  gap: 8px;
  border-style: dashed;
  background: transparent;
  box-shadow: none;
  color: var(--muted);
}
.course-grid .course-new:hover {
  background: var(--surface);
  border-color: var(--soft-line);
  color: var(--ink);
}
.course-new .ep-metric-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--muted);
}
.course-new:hover .ep-metric-icon {
  color: var(--accent);
  border-color: var(--soft-line);
  background: var(--soft);
}
.course-new strong {
  color: var(--ink);
  font-size: 14px;
}
.course-new small {
  color: var(--muted);
  font-size: 12px;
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
