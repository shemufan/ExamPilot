<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";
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
  selected,
  refresh: loadCourses,
  loading: coursesLoading,
  error: coursesError,
} = useCourses();
const materials = ref<Schema["Material"][]>([]);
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

const deletePreview = ref<Schema["DeletePreview"] | null>(null);
const deleteKey = ref("");
const opBusy = ref(false);
const opNotice = ref("");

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
    resetKnowledgeForm();
    opNotice.value = "";
    if (fileInput.value) fileInput.value.value = "";
  },
  { flush: "sync" },
);
function selectFiles(event: Event) {
  files.value = Array.from((event.target as HTMLInputElement).files ?? []);
  uploadKey.value = crypto.randomUUID();
  uploadError.value = "";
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
  resetKnowledgeForm();
  editingPoint.value = point;
  newKpTitle.value = point.title;
  newKpChapter.value = point.chapter;
  newKpDesc.value = point.description;
  knowledgeIncluded.value = point.included;
  draftSources.value = [...point.sources];
}

function addDraftSource(source: Schema["SourceRef"]) {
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
    if (point) {
      const result = await updateKnowledgePoint(point.id, {
        ...fields,
        revision: point.revision,
        ...(sourcesChanged.value ? { sourceChunkIds } : {}),
      });
      saved = result.knowledgePoint;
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
  try {
    const res = await updateKnowledgePoint(point.id, {
      revision: point.revision,
      included: !point.included,
    });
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
    <h1 id="materials-title">课程资料与知识结构</h1>
    <p class="intro">
      {{ selected?.name ?? "选择一门课程" }} · 阅读页可按来源定位到具体页码。
    </p>
    <p class="ep-hint">
      {{
        mockEnabled
          ? "开发演示使用固定、脱敏的资料页。"
          : "每份 PDF 不超过 20 MiB、50 页，上传前需要登录和已有的课程资料处理授权。"
      }}
      <RouterLink v-if="!mockEnabled" to="/consents">管理模型授权</RouterLink>
    </p>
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
          class="primary"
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

    <form
      v-if="!mockEnabled && selected"
      class="ep-card ep-fields"
      @submit.prevent="upload"
    >
      <label
        >课程 PDF<input
          ref="fileInput"
          type="file"
          accept=".pdf,application/pdf"
          multiple
          :disabled="uploading"
          @change="selectFiles"
      /></label>
      <button
        class="primary"
        type="submit"
        :disabled="uploading || !files.length"
      >
        {{ uploading ? "正在提交…" : "上传资料" }}
      </button>
      <p v-if="uploadError" class="ep-error" role="alert">{{ uploadError }}</p>
    </form>

    <div class="ep-grid">
      <article class="ep-card">
        <h2>课程资料</h2>
        <p v-if="!materials.length && !loading">暂无可用资料。</p>
        <ul class="ep-list">
          <li v-for="item in materials" :key="item.id">
            {{ item.fileName }} · {{ statuses[item.status] }}
            <div class="ep-actions">
              <RouterLink
                v-if="item.status === 'ready'"
                :to="{ path: '/learning', query: { material: item.id } }"
                >打开正文</RouterLink
              >
              <a
                v-if="!mockEnabled && item.status === 'ready'"
                :href="getMaterialPdfUrl(item.id)"
                target="_blank"
                rel="noopener"
                >原 PDF</a
              >
              <button
                v-if="!mockEnabled && item.status === 'failed'"
                type="button"
                :disabled="opBusy"
                @click="handleReprocess(item)"
              >
                重新处理
              </button>
              <button
                v-if="!mockEnabled && item.status !== 'deleted'"
                type="button"
                :disabled="opBusy"
                @click="handlePreviewDelete(item.id)"
              >
                删除
              </button>
            </div>
          </li>
        </ul>
      </article>
      <article class="ep-card">
        <h2>知识结构</h2>
        <p v-if="!points.length && !loading">暂无知识点。</p>
        <ul class="ep-list">
          <li v-for="point in points" :key="point.id">
            <strong>{{ point.title }}</strong>
            <span class="ep-badge">{{
              point.included ? "已纳入复习" : "未纳入"
            }}</span>
            <button
              v-if="!mockEnabled"
              type="button"
              :disabled="opBusy"
              @click="toggleIncluded(point)"
            >
              {{ point.included ? "移出范围" : "纳入范围" }}
            </button>
            <button
              v-if="!mockEnabled"
              type="button"
              :disabled="opBusy"
              @click="startKnowledgeEdit(point)"
            >
              编辑知识点
            </button>
            <div v-for="source in point.sources" :key="source.chunkId">
              <RouterLink
                v-if="source.valid"
                :to="{
                  path: '/learning',
                  query: { material: source.materialId, page: source.page },
                }"
                >{{ source.fileName }} · P.{{ source.page }}</RouterLink
              >
              <span v-else>来源已失效 · P.{{ source.page }}</span>
            </div>
          </li>
        </ul>
        <form
          v-if="!mockEnabled && selected"
          class="ep-fields"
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

    <article v-if="!mockEnabled && selected" class="ep-card ep-fields">
      <h2>课程来源定位检索（P0）</h2>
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
        <li v-for="hit in searchHits" :key="hit.chunkId">
          <p>{{ hit.text }}</p>
          <RouterLink
            v-if="hit.source.valid"
            :to="{
              path: '/learning',
              query: {
                material: hit.source.materialId,
                page: hit.source.page,
              },
            }"
            >{{ hit.source.fileName }} · P.{{ hit.source.page }}</RouterLink
          >
          <button
            v-if="hit.source.valid"
            type="button"
            :disabled="
              opBusy ||
              draftSources.some((source) => source.chunkId === hit.chunkId)
            "
            @click="addDraftSource(hit.source)"
          >
            引用到{{ editingPoint ? "当前知识点" : "新知识点" }}
          </button>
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

    <div
      v-if="materials.some((item) => item.status === 'ready')"
      class="ep-actions"
    >
      <RouterLink class="ep-button" to="/learning">先阅读资料</RouterLink>
      <RouterLink
        v-if="$router.hasRoute('assessment')"
        class="ep-button primary"
        to="/assessment"
        >选择是否参加诊断</RouterLink
      >
    </div>
  </section>
</template>
