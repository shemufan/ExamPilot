<script setup lang="ts">
import { Aim, Check, Collection, UploadFilled } from "@element-plus/icons-vue";
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";
import { setDiagnosticDecision } from "../assessment/api";
import { chooseDemo, demoAttempts } from "../assessment/demo";
import { getCourse, updateCourse } from "../courses/api";
import {
  cancelJob,
  confirmDeleteMaterial,
  createKnowledgePoint,
  getJob,
  getMaterialPdfUrl,
  listKnowledge,
  listMaterials,
  previewDeleteMaterial,
  reprocessMaterial,
  retryJob,
  searchCourseSources,
  updateKnowledgePoint,
  uploadDocuments,
} from "./data";

type Schema = components["schemas"];
const {
  courses,
  selected,
  select,
  refresh: loadCourses,
  loading: coursesLoading,
  error: coursesError,
} = useCourses();
const materials = ref<Schema["Material"][]>([]);
const router = useRouter();
const decisionBusy = ref(false);
const decisionError = ref("");
const readyMaterial = computed(() =>
  materials.value.find((item) => item.status === "ready"),
);
const decision = computed(() =>
  selected.value
    ? ((mockEnabled ? demoAttempts[selected.value.id]?.decision : null) ??
      selected.value.diagnosticDecision)
    : null,
);
async function chooseDiagnostic(choice: "deferred" | "skipped") {
  const course = selected.value;
  if (!course || decisionBusy.value) return;
  decisionBusy.value = true;
  decisionError.value = "";
  try {
    if (mockEnabled) chooseDemo(course.id, choice);
    else {
      await setDiagnosticDecision(course.id, course.revision, choice);
      await loadCourses();
    }
    if (selected.value?.id === course.id && choice === "deferred") {
      void router.push({
        path: "/learning",
        query: { material: readyMaterial.value?.id },
      });
    }
  } catch (cause) {
    if (selected.value?.id === course.id)
      decisionError.value = formatError(cause, "诊断选择保存失败。");
  } finally {
    decisionBusy.value = false;
  }
}
const points = ref<Schema["KnowledgePoint"][]>([]);
const activeJobs = ref<Schema["Job"][]>([]);
const activeJobIds = ref<string[]>([]);
const jobNotice = ref("");
const failedJob = ref<Schema["FailedJob"] | null>(null);
const error = ref("");
const loading = ref(false);
const reload = ref(0);
const files = ref<File[]>([]);
const uploadKey = ref("");
const uploading = ref(false);
const uploadError = ref("");
const fileInput = ref<HTMLInputElement | null>(null);
const dragging = ref(false);
const knowledgeFormOpen = ref(false);

const deletePreview = ref<Schema["DeletePreview"] | null>(null);
const deleteKey = ref("");
const opBusy = ref(false);
const opNotice = ref("");
const planImpact = ref<Schema["PlanImpact"] | null>(null);
const scopeEditMode = ref(false);
const scopeDraftIds = ref<string[]>([]);
const kpSearch = ref("");
const kpFilter = ref<"all" | "included" | "excluded">("all");
const filteredPoints = computed(() => {
  const term = kpSearch.value.trim().toLowerCase();
  return points.value.filter((point) => {
    if (kpFilter.value === "included" && !point.included) return false;
    if (kpFilter.value === "excluded" && point.included) return false;
    if (!term) return true;
    return (
      point.title.toLowerCase().includes(term) ||
      point.chapter.toLowerCase().includes(term) ||
      point.description.toLowerCase().includes(term)
    );
  });
});

function formatFileSize(bytes: number) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function removeSelectedFile(index: number) {
  files.value = files.value.filter((_, idx) => idx !== index);
  uploadKey.value = files.value.length ? crypto.randomUUID() : "";
  if (!files.value.length && fileInput.value) fileInput.value.value = "";
}

function clearSelectedFiles() {
  files.value = [];
  uploadKey.value = "";
  if (fileInput.value) fileInput.value.value = "";
}

const newKpTitle = ref("");
const newKpChapter = ref("未分类");
const newKpDesc = ref("");
const knowledgeIncluded = ref(true);
const editingPoint = ref<Schema["KnowledgePoint"] | null>(null);
const draftSources = ref<Schema["SourceRef"][]>([]);
const sourcesChanged = ref(false);
let pendingKnowledgeCreate: { signature: string; key: string } | null = null;

const searchQuery = ref("");
const searchHits = ref<Schema["SearchHit"][]>([]);
const searchTotal = ref<number | null>(null);
const nextSearchOffset = ref(0);
const searching = ref(false);
const searchError = ref("");
let searchRequestId = 0;

function clearSourceSearch() {
  searchRequestId++;
  searchHits.value = [];
  searchTotal.value = null;
  nextSearchOffset.value = 0;
  searching.value = false;
  searchError.value = "";
}

watch(searchQuery, clearSourceSearch, { flush: "sync" });

function formatError(cause: unknown, fallback: string) {
  if (cause instanceof ApiError) return `${cause.code} · ${cause.message}`;
  return cause instanceof Error ? cause.message : fallback;
}

watch(
  () => selected.value?.id,
  () => {
    files.value = [];
    uploadKey.value = "";
    activeJobIds.value = [];
    activeJobs.value = [];
    jobNotice.value = "";
    failedJob.value = null;
    uploadError.value = "";
    deletePreview.value = null;
    clearSourceSearch();
    decisionError.value = "";
    resetKnowledgeForm();
    opNotice.value = "";
    if (fileInput.value) fileInput.value.value = "";
  },
  { flush: "sync" },
);
function setFiles(selection: FileList | null) {
  files.value = Array.from(selection ?? []);
  uploadKey.value = crypto.randomUUID();
  uploadError.value = "";
}
function selectFiles(event: Event) {
  setFiles((event.target as HTMLInputElement).files);
}
function dropFiles(event: DragEvent) {
  dragging.value = false;
  if (uploading.value || !event.dataTransfer?.files.length) return;
  if (fileInput.value) fileInput.value.value = "";
  setFiles(event.dataTransfer.files);
}
async function upload() {
  const id = selected.value?.id;
  if (!id || !files.value.length || uploading.value) return;
  uploading.value = true;
  uploadError.value = "";
  jobNotice.value = "";
  failedJob.value = null;
  try {
    const receipt = await uploadDocuments(id, files.value, uploadKey.value);
    if (id !== selected.value?.id) return;
    if (fileInput.value) fileInput.value.value = "";
    files.value = [];
    uploadKey.value = "";
    activeJobIds.value = Array.from(
      new Set([
        ...activeJobIds.value,
        ...receipt.jobs.map((item) => item.jobId),
      ]),
    );
    reload.value++;
  } catch (cause) {
    if (id === selected.value?.id)
      uploadError.value = formatError(cause, "上传失败。");
  } finally {
    uploading.value = false;
  }
}

async function handleCancelJob(jobId: string) {
  if (opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    await cancelJob(jobId, crypto.randomUUID());
    opNotice.value = `已请求取消任务 ${jobId}。`;
    reload.value++;
  } catch (cause) {
    uploadError.value = formatError(cause, "取消任务失败。");
  } finally {
    opBusy.value = false;
  }
}

async function handleRetryJob(jobId: string) {
  if (opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    const receipt = await retryJob(jobId, crypto.randomUUID());
    failedJob.value = null;
    jobNotice.value = "";
    activeJobIds.value = Array.from(
      new Set([...activeJobIds.value, receipt.jobId]),
    );
    opNotice.value = `已重新提交任务 ${receipt.jobId}。`;
    reload.value++;
  } catch (cause) {
    uploadError.value = formatError(cause, "重试任务失败。");
  } finally {
    opBusy.value = false;
  }
}

async function handleReprocess(material: Schema["Material"]) {
  if (opBusy.value || !selected.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    const receipt = await reprocessMaterial(
      material.id,
      material.revision,
      selected.value.id,
      crypto.randomUUID(),
    );
    activeJobIds.value = Array.from(
      new Set([...activeJobIds.value, receipt.jobId]),
    );
    opNotice.value = `已触发重新处理「${material.fileName}」。`;
    reload.value++;
  } catch (cause) {
    uploadError.value = formatError(cause, "重新处理失败。");
  } finally {
    opBusy.value = false;
  }
}

async function handlePreviewDelete(materialId: string) {
  if (opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    deletePreview.value = await previewDeleteMaterial(materialId);
    deleteKey.value = crypto.randomUUID();
  } catch (cause) {
    uploadError.value = formatError(cause, "无法获取删除影响预览。");
  } finally {
    opBusy.value = false;
  }
}

async function handleConfirmDelete() {
  if (opBusy.value || !deletePreview.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    const res = await confirmDeleteMaterial(
      deletePreview.value.resourceId,
      deletePreview.value.deleteToken,
      deleteKey.value,
    );
    deletePreview.value = null;
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
    opNotice.value = `资料已删除（受影响任务 ${res.counts.affectedTasks} 项）。`;
    reload.value++;
  } catch (cause) {
    uploadError.value = formatError(cause, "删除资料失败。");
  } finally {
    opBusy.value = false;
  }
}

function resetKnowledgeForm() {
  editingPoint.value = null;
  newKpTitle.value = "";
  newKpChapter.value = "未分类";
  newKpDesc.value = "";
  knowledgeIncluded.value = true;
  draftSources.value = [];
  sourcesChanged.value = false;
  pendingKnowledgeCreate = null;
}

function startKnowledgeEdit(point: Schema["KnowledgePoint"]) {
  knowledgeFormOpen.value = true;
  resetKnowledgeForm();
  editingPoint.value = point;
  newKpTitle.value = point.title;
  newKpChapter.value = point.chapter;
  newKpDesc.value = point.description;
  knowledgeIncluded.value = point.included;
  draftSources.value = [...point.sources];
}

function addDraftSource(source: Schema["SourceRef"]) {
  knowledgeFormOpen.value = true;
  if (
    !source.valid ||
    draftSources.value.some((item) => item.chunkId === source.chunkId)
  )
    return;
  draftSources.value.push(source);
  sourcesChanged.value = true;
}

function removeDraftSource(chunkId: string) {
  draftSources.value = draftSources.value.filter(
    (item) => item.chunkId !== chunkId,
  );
  sourcesChanged.value = true;
}

async function saveKnowledgePoint() {
  const id = selected.value?.id;
  if (!id || mockEnabled || opBusy.value || !newKpTitle.value.trim()) return;
  opBusy.value = true;
  uploadError.value = "";
  const point = editingPoint.value;
  const fields = {
    title: newKpTitle.value.trim(),
    chapter: newKpChapter.value.trim() || "未分类",
    description: newKpDesc.value.trim(),
    included: knowledgeIncluded.value,
  };
  const sourceChunkIds = draftSources.value
    .filter((source) => source.valid)
    .map((source) => source.chunkId);
  try {
    let saved: Schema["KnowledgePoint"];
    let impact: Schema["PlanImpact"] | null = null;
    if (point) {
      const result = await updateKnowledgePoint(point.id, {
        ...fields,
        revision: point.revision,
        ...(sourcesChanged.value ? { sourceChunkIds } : {}),
      });
      saved = result.knowledgePoint;
      impact = result.planImpact;
    } else {
      const signature = JSON.stringify({ id, ...fields, sourceChunkIds });
      if (pendingKnowledgeCreate?.signature !== signature) {
        pendingKnowledgeCreate = { signature, key: crypto.randomUUID() };
      }
      saved = await createKnowledgePoint(id, {
        ...fields,
        sourceChunkIds,
        idempotencyKey: pendingKnowledgeCreate.key,
      });
    }
    if (id !== selected.value?.id) return;
    resetKnowledgeForm();
    planImpact.value = impact?.reviewSuggested ? impact : null;
    opNotice.value = `已${point ? "更新" : "新增"}知识点「${saved.title}」。`;
    reload.value++;
  } catch (cause) {
    if (id === selected.value?.id) {
      uploadError.value = formatError(cause, "保存知识点失败。");
      if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
        resetKnowledgeForm();
        reload.value++;
      }
    }
  } finally {
    opBusy.value = false;
  }
}

async function toggleIncluded(point: Schema["KnowledgePoint"]) {
  if (mockEnabled || opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  planImpact.value = null;
  try {
    const res = await updateKnowledgePoint(point.id, {
      revision: point.revision,
      included: !point.included,
    });
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
    opNotice.value = res.knowledgePoint.included
      ? `已将「${point.title}」纳入复习范围。`
      : `已将「${point.title}」移出复习范围。`;
    reload.value++;
  } catch (cause) {
    uploadError.value = formatError(cause, "更新知识点复习范围失败。");
  } finally {
    opBusy.value = false;
  }
}

function startScopeEdit() {
  scopeDraftIds.value = points.value
    .filter((item) => item.included)
    .map((item) => item.id);
  scopeEditMode.value = true;
  uploadError.value = "";
}

function toggleScopeDraft(pointId: string) {
  scopeDraftIds.value = scopeDraftIds.value.includes(pointId)
    ? scopeDraftIds.value.filter((id) => id !== pointId)
    : [...scopeDraftIds.value, pointId];
}

async function saveBulkScope() {
  const course = selected.value;
  if (!course || mockEnabled || opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  planImpact.value = null;
  try {
    const latest = await getCourse(course.id);
    if (selected.value?.id !== course.id) return;
    const res = await updateCourse(course.id, {
      revision: latest.revision,
      includedKnowledgePointIds: scopeDraftIds.value,
    });
    if (selected.value?.id !== course.id) return;
    scopeEditMode.value = false;
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
    opNotice.value = `已批量保存学习范围（纳入 ${scopeDraftIds.value.length} / ${points.value.length} 个知识点）。`;
    await loadCourses();
    reload.value++;
  } catch (cause) {
    if (selected.value?.id === course.id) {
      uploadError.value = formatError(cause, "批量更新学习范围失败。");
    }
  } finally {
    opBusy.value = false;
  }
}

async function runSourceSearch(offset = 0) {
  const id = selected.value?.id;
  const query = searchQuery.value.trim();
  if (!id || mockEnabled || searching.value || !query) return;
  if (offset === 0) clearSourceSearch();
  const requestId = ++searchRequestId;
  searching.value = true;
  searchError.value = "";
  try {
    const page = await searchCourseSources(id, query, offset);
    if (requestId !== searchRequestId) return;
    const loaded = new Set(searchHits.value.map((hit) => hit.chunkId));
    searchHits.value.push(
      ...page.items.filter((hit) => !loaded.has(hit.chunkId)),
    );
    nextSearchOffset.value = offset + page.items.length;
    searchTotal.value = page.total;
  } catch (cause) {
    if (requestId === searchRequestId) {
      searchError.value = formatError(cause, "课程来源检索暂不可用。");
    }
  } finally {
    if (requestId === searchRequestId) searching.value = false;
  }
}

onMounted(loadCourses);
watch(
  [() => selected.value?.id, reload],
  async ([id], _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    materials.value = [];
    points.value = [];
    error.value = "";
    scopeEditMode.value = false;
    scopeDraftIds.value = [];
    planImpact.value = null;
    if (!id) return;
    loading.value = true;
    try {
      const [nextMaterials, nextPoints] = await Promise.all([
        listMaterials(id),
        listKnowledge(id),
      ]);
      if (!active) return;
      materials.value = nextMaterials;
      points.value = nextPoints;
      activeJobIds.value = Array.from(
        new Set(
          nextMaterials
            .filter(
              (item) =>
                item.status === "processing" || item.status === "pending",
            )
            .map((item) => item.jobId),
        ),
      );
    } catch (cause) {
      if (active) error.value = formatError(cause, "资料暂不可用。");
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);
watch(
  () => activeJobIds.value.join(","),
  (joined, _, onCleanup) => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    onCleanup(() => {
      active = false;
      clearTimeout(timer);
    });
    const ids = joined ? joined.split(",") : [];
    activeJobs.value = [];
    if (!ids.length || mockEnabled) return;
    async function tick() {
      try {
        const results = await Promise.all(ids.map((id) => getJob(id)));
        if (!active) return;
        activeJobs.value = results.filter(
          (item) => item.status === "pending" || item.status === "running",
        );
        const failed = results.find(
          (item) => item.status === "failed" || item.status === "cancelled",
        );
        if (
          failed &&
          (failed.status === "failed" || failed.status === "cancelled")
        ) {
          failedJob.value = failed.status === "failed" ? failed : null;
          jobNotice.value = `任务 ${failed.stage} 阶段${failed.status === "failed" ? "失败" : "已取消"}：${failed.error.message}`;
        }
        if (activeJobs.value.length < results.length) {
          reload.value++;
        }
        if (activeJobs.value.length > 0) {
          timer = setTimeout(tick, 2000);
        }
      } catch (cause) {
        if (active) error.value = formatError(cause, "暂时无法恢复任务状态。");
      }
    }
    void tick();
  },
);
const courseOptions = computed(() =>
  courses.value.map((course) => ({ value: course.id, label: course.name })),
);
const statuses = {
  pending: "待处理",
  processing: "处理中",
  ready: "可阅读",
  failed: "处理失败",
  deleted: "已删除",
};
</script>

<template>
  <section aria-labelledby="materials-title">
    <header class="ep-page-head">
      <div>
        <h1 id="materials-title">课程资料与知识结构</h1>
      </div>
      <div class="ep-actions">
        <RouterLink
          v-if="!mockEnabled"
          class="ep-button tone-amber"
          to="/consents"
          >模型授权</RouterLink
        >
        <label v-if="courses.length" class="ep-course-select"
          >当前课程
          <AppSelect
            :model-value="selected?.id ?? ''"
            :options="courseOptions"
            aria-label="当前课程"
            @change="select(String($event))"
          />
        </label>
      </div>
    </header>
    <p v-if="loading || coursesLoading" role="status">正在加载资料…</p>
    <p v-if="error || coursesError" class="ep-error" role="alert">
      {{ error || coursesError }}
      <button
        type="button"
        @click="
          loadCourses();
          reload++;
        "
      >
        重试
      </button>
    </p>
    <p v-if="opNotice" role="status">{{ opNotice }}</p>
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
      <RouterLink class="ep-button tone-teal" to="/plan"
        >前往复习计划</RouterLink
      >
    </div>
    <div v-for="item in activeJobs" :key="item.jobId" class="ep-actions">
      <span role="status"
        >任务状态 · {{ item.status }}（{{ item.stage }}）</span
      >
      <button
        type="button"
        :disabled="opBusy"
        @click="handleCancelJob(item.jobId)"
      >
        取消任务
      </button>
    </div>
    <p v-if="jobNotice" class="ep-error" role="alert">
      {{ jobNotice }}
      <button
        v-if="failedJob?.canRetry"
        type="button"
        :disabled="opBusy"
        @click="handleRetryJob(failedJob.jobId)"
      >
        重试任务
      </button>
    </p>

    <article v-if="deletePreview" class="ep-card ep-fields" role="alert">
      <h2>确认删除资料影响预览</h2>
      <p>
        将清理关联知识点来源、影响计划任务
        {{ deletePreview.counts.affectedTasks }}
        项（已发布计划不会被自动重写）。
      </p>
      <ul v-if="deletePreview.warnings.length" class="ep-list">
        <li v-for="warning in deletePreview.warnings" :key="warning">
          {{ warning }}
        </li>
      </ul>
      <div class="ep-actions">
        <button
          class="tone-danger"
          type="button"
          :disabled="opBusy"
          @click="handleConfirmDelete"
        >
          确认删除资料
        </button>
        <button type="button" :disabled="opBusy" @click="deletePreview = null">
          取消
        </button>
      </div>
    </article>

    <div v-if="selected" class="materials-grid">
      <div class="materials-column">
        <form
          v-if="!mockEnabled"
          class="ep-card ep-fields"
          @submit.prevent="upload"
        >
          <h2>上传课程资料</h2>
          <div
            class="materials-drop"
            :class="{ 'is-dragging': dragging }"
            @dragover.prevent="dragging = !uploading"
            @dragleave="dragging = false"
            @drop.prevent="dropFiles"
          >
            <span class="ep-metric-icon"
              ><UploadFilled aria-hidden="true"
            /></span>
            <div>
              <strong>上传新资料</strong
              ><span class="ep-muted">PDF · ≤ 20 MiB · ≤ 50 页</span>
            </div>
            <button
              type="button"
              class="tone-teal"
              :disabled="uploading"
              @click="fileInput?.click()"
            >
              选择 PDF
            </button>
            <input
              ref="fileInput"
              type="file"
              accept=".pdf,application/pdf"
              multiple
              :disabled="uploading"
              @change="selectFiles"
              hidden
            />
          </div>
          <ul v-if="files.length" class="ep-list" aria-label="待上传文件">
            <li
              v-for="(file, index) in files"
              :key="file.name + '-' + index"
              class="ep-row-card ep-card-head"
            >
              <span>
                <strong>{{ file.name }}</strong>
                <small class="ep-muted">
                  · {{ formatFileSize(file.size) }}</small
                >
              </span>
              <button
                type="button"
                class="ep-btn-sm tone-danger"
                :disabled="uploading"
                @click="removeSelectedFile(index)"
              >
                移除
              </button>
            </li>
          </ul>
          <div v-if="files.length" class="ep-actions">
            <button
              type="button"
              class="ep-btn-sm tone-danger"
              :disabled="uploading"
              @click="clearSelectedFiles"
            >
              清空已选（{{ files.length }} 份）
            </button>
          </div>
          <button
            class="primary"
            type="submit"
            :disabled="uploading || !files.length"
          >
            {{ uploading ? "正在提交…" : "上传资料" }}
          </button>
          <p v-if="uploadError" class="ep-error" role="alert">
            {{ uploadError }}
          </p>
        </form>

        <article class="ep-card">
          <header class="ep-card-head">
            <h2>已上传资料</h2>
            <span class="ep-badge">{{ materials.length }} 份</span>
          </header>
          <p v-if="!materials.length && !loading" class="ep-empty">暂无资料</p>
          <ul class="ep-list materials-doc-list">
            <li
              v-for="item in materials"
              :key="item.id"
              class="materials-doc-row"
            >
              <span class="pdf-badge" aria-hidden="true">PDF</span>
              <div class="materials-doc-main">
                <div class="ep-card-head">
                  <strong>{{ item.fileName }}</strong
                  ><span class="ep-badge" :data-state="item.status">{{
                    statuses[item.status]
                  }}</span>
                </div>
                <small v-if="item.pageCount" class="ep-muted"
                  >{{ item.pageCount }} 页</small
                >
                <div class="ep-actions">
                  <RouterLink
                    v-if="item.status === 'ready'"
                    class="ep-button ep-btn-sm tone-teal"
                    :to="{ path: '/learning', query: { material: item.id } }"
                    >打开正文</RouterLink
                  >
                  <a
                    v-if="!mockEnabled && item.status === 'ready'"
                    class="ep-button ep-btn-sm tone-indigo"
                    :href="getMaterialPdfUrl(item.id)"
                    target="_blank"
                    rel="noopener"
                    >原 PDF</a
                  >
                  <button
                    v-if="!mockEnabled && item.status === 'failed'"
                    type="button"
                    class="ep-btn-sm tone-amber"
                    :disabled="opBusy"
                    @click="handleReprocess(item)"
                  >
                    重新处理
                  </button>
                  <button
                    v-if="!mockEnabled && item.status !== 'deleted'"
                    type="button"
                    class="ep-btn-sm tone-danger"
                    :disabled="opBusy"
                    @click="handlePreviewDelete(item.id)"
                  >
                    删除
                  </button>
                </div>
              </div>
            </li>
          </ul>
          <aside v-if="readyMaterial" class="ep-banner materials-choice">
            <span class="ep-metric-icon"><Aim aria-hidden="true" /></span>
            <div>
              <h3>
                {{
                  decision === "skipped"
                    ? "已跳过本次诊断"
                    : decision === "completed"
                      ? "已有测评记录"
                      : "资料已就绪"
                }}
              </h3>
              <div class="ep-actions">
                <button
                  v-if="decision !== 'skipped' && decision !== 'completed'"
                  type="button"
                  class="tone-teal"
                  :disabled="decisionBusy"
                  @click="chooseDiagnostic('deferred')"
                >
                  先阅读资料
                </button>
                <RouterLink
                  v-else
                  class="ep-button tone-teal"
                  :to="{
                    path: '/learning',
                    query: { material: readyMaterial.id },
                  }"
                  >继续阅读</RouterLink
                >
                <button
                  v-if="decision !== 'skipped' && decision !== 'completed'"
                  type="button"
                  class="tone-amber"
                  :disabled="decisionBusy"
                  @click="chooseDiagnostic('skipped')"
                >
                  暂不参加
                </button>
                <RouterLink class="ep-button primary" to="/assessment">{{
                  decision === "completed" ? "查看测评" : "参加诊断"
                }}</RouterLink>
              </div>
              <p v-if="decisionError" class="ep-error" role="alert">
                {{ decisionError }}
              </p>
            </div>
          </aside>
        </article>
      </div>
      <article id="knowledge-review" class="ep-card materials-knowledge">
        <header class="ep-card-head">
          <h2 class="ep-row">
            <Collection class="ep-icon" aria-hidden="true" />知识结构
          </h2>
          <div v-if="!mockEnabled" class="ep-actions">
            <button
              v-if="points.length && !scopeEditMode"
              type="button"
              class="tone-indigo"
              :disabled="opBusy"
              @click="startScopeEdit"
            >
              批量调整范围
            </button>
            <button
              type="button"
              class="tone-teal"
              :aria-expanded="knowledgeFormOpen"
              aria-controls="knowledge-editor"
              @click="knowledgeFormOpen = !knowledgeFormOpen"
            >
              {{ knowledgeFormOpen ? "收起编辑器" : "添加知识点" }}
            </button>
          </div>
        </header>
        <div
          v-if="!mockEnabled && scopeEditMode"
          class="ep-banner materials-scope-bar"
          role="region"
          aria-label="批量调整学习范围"
        >
          <span>
            已勾选 {{ scopeDraftIds.length }} / {{ points.length }} 个知识点
            <small v-if="!scopeDraftIds.length" class="ep-muted"
              >（清空后暂无法生成新计划）</small
            >
          </span>
          <div class="ep-actions">
            <button
              type="button"
              :disabled="opBusy"
              @click="scopeDraftIds = points.map((item) => item.id)"
            >
              全选
            </button>
            <button
              type="button"
              :disabled="opBusy"
              @click="scopeDraftIds = []"
            >
              清空
            </button>
            <button
              type="button"
              class="primary"
              :disabled="opBusy"
              @click="saveBulkScope"
            >
              {{ opBusy ? "正在保存…" : "保存范围" }}
            </button>
            <button
              type="button"
              :disabled="opBusy"
              @click="scopeEditMode = false"
            >
              取消
            </button>
          </div>
        </div>
        <div v-if="points.length" class="materials-kp-filter">
          <input
            v-model="kpSearch"
            type="search"
            class="ep-control"
            aria-label="筛选知识点或章节"
            placeholder="筛选知识点或章节…"
          />
          <div
            class="ep-tabs kp-filter-tabs"
            role="group"
            aria-label="按复习范围筛选"
          >
            <button
              type="button"
              :aria-pressed="kpFilter === 'all'"
              @click="kpFilter = 'all'"
            >
              全部 {{ points.length }}
            </button>
            <button
              type="button"
              :aria-pressed="kpFilter === 'included'"
              @click="kpFilter = 'included'"
            >
              已纳入 {{ points.filter((p) => p.included).length }}
            </button>
            <button
              type="button"
              :aria-pressed="kpFilter === 'excluded'"
              @click="kpFilter = 'excluded'"
            >
              未纳入 {{ points.filter((p) => !p.included).length }}
            </button>
          </div>
        </div>
        <p v-if="!points.length && !loading" class="ep-empty">暂无知识点</p>
        <p v-else-if="!filteredPoints.length" class="ep-empty">
          没有匹配的知识点
        </p>
        <ul v-else class="ep-list">
          <li
            v-for="point in filteredPoints"
            :key="point.id"
            class="materials-knowledge-row"
          >
            <input
              v-if="!mockEnabled && scopeEditMode"
              type="checkbox"
              class="scope-checkbox"
              :aria-label="'纳入复习范围：' + point.title"
              :checked="scopeDraftIds.includes(point.id)"
              @change="toggleScopeDraft(point.id)"
            />
            <span v-else class="review-check" :data-checked="point.included"
              ><Check v-if="point.included" class="ep-icon" aria-hidden="true"
            /></span>
            <div>
              <div class="ep-card-head">
                <div>
                  <small class="ep-muted">{{ point.chapter }}</small
                  ><br /><strong>{{ point.title }}</strong>
                </div>
                <span
                  class="ep-badge"
                  :data-state="point.included ? 'ready' : undefined"
                  >{{ point.included ? "已纳入复习" : "未纳入" }}</span
                >
              </div>
              <p v-if="point.description" class="ep-muted">
                {{ point.description }}
              </p>
              <div v-if="!mockEnabled" class="ep-actions">
                <button
                  type="button"
                  class="ep-btn-sm tone-teal"
                  :disabled="opBusy"
                  @click="toggleIncluded(point)"
                >
                  {{ point.included ? "移出范围" : "纳入范围" }}
                </button>
                <button
                  type="button"
                  class="ep-btn-sm tone-indigo"
                  :disabled="opBusy"
                  @click="startKnowledgeEdit(point)"
                >
                  编辑知识点
                </button>
              </div>
              <div
                v-if="point.sources.length"
                class="ep-actions materials-source-links"
              >
                <template v-for="source in point.sources" :key="source.chunkId">
                  <RouterLink
                    v-if="source.valid"
                    class="ep-button ep-btn-sm tone-teal"
                    :to="{
                      path: '/learning',
                      query: {
                        material: source.materialId,
                        page: source.page,
                        ...(mockEnabled ? {} : { chunk: source.chunkId }),
                      },
                    }"
                    >{{ source.fileName }} · P.{{ source.page }}</RouterLink
                  >
                  <span v-else class="ep-badge"
                    >来源已失效 · P.{{ source.page }}</span
                  >
                </template>
              </div>
            </div>
          </li>
        </ul>
        <form
          v-if="!mockEnabled"
          v-show="knowledgeFormOpen"
          id="knowledge-editor"
          class="ep-fields materials-editor"
          @submit.prevent="saveKnowledgePoint"
        >
          <h3>{{ editingPoint ? "编辑知识点" : "新增手动知识点" }}</h3>
          <label
            >知识点标题<input v-model="newKpTitle" maxlength="120" required
          /></label>
          <label>章节<input v-model="newKpChapter" maxlength="120" /></label>
          <label
            >说明（可留空）<textarea
              v-model="newKpDesc"
              rows="2"
              maxlength="2000"
            />
          </label>
          <label
            ><input v-model="knowledgeIncluded" type="checkbox" />
            纳入复习范围</label
          >
          <ul v-if="draftSources.length" class="ep-list">
            <li v-for="source in draftSources" :key="source.chunkId">
              {{ source.fileName }} · P.{{ source.page
              }}<span v-if="!source.valid"> · 已失效</span>
              <button
                type="button"
                :disabled="opBusy"
                @click="removeDraftSource(source.chunkId)"
              >
                移除引用
              </button>
            </li>
          </ul>
          <button type="submit" :disabled="opBusy || !newKpTitle.trim()">
            {{ editingPoint ? "保存知识点" : "添加手动知识点" }}
          </button>
          <button
            v-if="editingPoint"
            type="button"
            :disabled="opBusy"
            @click="resetKnowledgeForm"
          >
            取消编辑
          </button>
        </form>
      </article>
    </div>

    <article v-else-if="!coursesLoading && !coursesError" class="ep-card">
      <h2>先选择一门课程</h2>
      <div class="ep-actions">
        <RouterLink class="ep-button primary" to="/courses"
          >前往课程与考试</RouterLink
        >
      </div>
    </article>
    <article
      v-if="!mockEnabled && selected"
      class="ep-card ep-fields materials-search"
    >
      <h2>检索课程资料原文</h2>
      <form class="ep-actions" @submit.prevent="runSourceSearch()">
        <input
          v-model="searchQuery"
          class="ep-control"
          placeholder="输入关键词定位课程讲义页码"
        />
        <button
          type="submit"
          class="primary"
          :disabled="searching || !searchQuery.trim()"
        >
          {{ searching ? "正在检索…" : "检索来源" }}
        </button>
      </form>
      <ul v-if="searchHits.length" class="ep-list">
        <li
          v-for="hit in searchHits"
          :key="hit.chunkId"
          class="ep-row-card ep-fields"
        >
          <p>{{ hit.text }}</p>
          <div class="ep-actions">
            <RouterLink
              v-if="hit.source.valid"
              class="ep-button ep-btn-sm tone-teal"
              :to="{
                path: '/learning',
                query: {
                  material: hit.source.materialId,
                  page: hit.source.page,
                  chunk: hit.source.chunkId,
                },
              }"
              >{{ hit.source.fileName }} · P.{{ hit.source.page }}</RouterLink
            >
            <button
              v-if="hit.source.valid"
              type="button"
              class="ep-btn-sm tone-indigo"
              :disabled="
                opBusy ||
                draftSources.some((source) => source.chunkId === hit.chunkId)
              "
              @click="addDraftSource(hit.source)"
            >
              引用到{{ editingPoint ? "当前知识点" : "新知识点" }}
            </button>
          </div>
        </li>
      </ul>
      <p v-if="searchError" role="alert">{{ searchError }}</p>
      <p v-else-if="searchTotal === 0" role="status">未找到相关来源。</p>
      <div
        v-if="searchTotal !== null && nextSearchOffset < searchTotal"
        class="ep-actions"
      >
        <button
          type="button"
          :disabled="searching"
          @click="runSourceSearch(nextSearchOffset)"
        >
          加载更多
        </button>
      </div>
    </article>
  </section>
</template>

<style scoped>
.materials-grid {
  display: grid;
  grid-template-columns: minmax(0, 0.88fr) minmax(0, 1.12fr);
  gap: 18px;
  margin-top: 16px;
  align-items: start;
}
.materials-column {
  display: grid;
  gap: 18px;
  min-width: 0;
}
.materials-column > .ep-card {
  margin-top: 0;
}
.materials-drop {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 14px;
  border: 1px dashed var(--soft-line);
  padding: 22px 16px;
  border-radius: 11px;
  background: var(--surface-alt);
}
.materials-drop.is-dragging {
  background: var(--soft);
  border-color: var(--accent);
}
.materials-drop strong,
.materials-drop .ep-muted {
  display: block;
}
.materials-drop .ep-metric-icon {
  width: 48px;
  height: 48px;
  border-radius: 14px;
}
.materials-doc-list {
  gap: 0;
  margin-top: 14px;
  border-top: 1px solid var(--line-soft);
}
.materials-doc-row {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr);
  align-items: start;
  gap: 12px;
  padding: 13px 0;
  border-bottom: 1px solid var(--line-soft);
}
.materials-doc-row:last-child {
  border-bottom: 0;
}
.pdf-badge {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 10px;
  font-weight: 800;
}
.materials-doc-main {
  min-width: 0;
}
.materials-doc-main .ep-actions {
  margin-top: 7px;
}
.materials-choice {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  padding: 15px;
  margin-top: 14px;
}
.materials-choice p {
  margin: 5px 0;
  color: var(--muted);
  font-size: 12px;
}
.materials-choice .ep-actions {
  margin-top: 10px;
}
.materials-knowledge > .ep-list {
  gap: 0;
  margin-top: 14px;
}
.materials-knowledge-row {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  align-items: start;
  gap: 11px;
  padding: 13px 0;
  border-block-start: 1px solid var(--line-soft);
  overflow-wrap: anywhere;
}
.review-check {
  display: grid;
  place-items: center;
  width: 23px;
  height: 23px;
  border: 1px solid var(--line);
  border-radius: 7px;
  margin-top: 3px;
  background: var(--surface-alt);
}
.review-check[data-checked="true"] {
  background: #4dac8f;
  color: #ffffff;
  border-color: transparent;
}
.materials-scope-bar {
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.scope-checkbox {
  width: 18px;
  height: 18px;
  margin-top: 4px;
  accent-color: var(--accent-fill);
  cursor: pointer;
}
.materials-source-links {
  margin-top: 4px;
}
.materials-kp-filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
}
.materials-kp-filter input {
  flex: 1 1 180px;
}
.kp-filter-tabs {
  flex: none;
}
.materials-knowledge-row .ep-actions {
  margin: 6px 0;
}
.materials-editor,
.materials-search {
  margin-top: 20px;
}
.materials-editor {
  padding-top: 13px;
  border-top: 1px solid var(--line);
}
.ep-row-card .ep-actions {
  margin-top: 7px;
}
.ep-row-card .ep-icon {
  color: var(--accent);
}
@media (max-width: 970px) {
  .materials-grid {
    grid-template-columns: 1fr;
  }
}
</style>
