<script setup lang="ts">
import {
  Aim,
  ArrowDown,
  Check,
  Close,
  Collection,
  Document,
  UploadFilled,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import { useCourses } from "../../workspace/courses";
import {
  describeJob,
  formatPlanImpactReasons,
  formatUserError,
} from "../../workspace/jobPresentation";
import type { components } from "../../types/api.generated";
import { setDiagnosticDecision } from "../assessment/api";
import { chooseDemo, demoAttempts } from "../assessment/demo";
import { getCourse, updateCourse } from "../courses/api";
import ConsentAction from "../consents/ConsentAction.vue";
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
const uploadConsentRecovery = ref(false);
const rowRecovery = ref<{
  id: string;
  message: string;
  needsConsent: boolean;
} | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);
const dragging = ref(false);
const knowledgeDialog = ref<HTMLDialogElement | null>(null);
const knowledgeFormOpen = ref(false);
const collapsedChapters = ref<Record<string, boolean>>({});

const deletePreview = ref<Schema["DeletePreview"] | null>(null);
const deleteKey = ref("");
const opBusy = ref(false);
const opNotice = ref("");
const planImpact = ref<Schema["PlanImpact"] | null>(null);
const scopeEditMode = ref(false);
const scopeDraftIds = ref<string[]>([]);
const scopeBaseline = ref<Schema["KnowledgePoint"][]>([]);
const scopeConflict = ref<{
  revision: number;
  points: Schema["KnowledgePoint"][];
} | null>(null);
const scopeRevision = ref(0);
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
const groupedPoints = computed(() => {
  const groups = new Map<string, Schema["KnowledgePoint"][]>();
  for (const point of filteredPoints.value) {
    const chapter = point.chapter?.trim() || "未分类";
    const list = groups.get(chapter);
    if (list) list.push(point);
    else groups.set(chapter, [point]);
  }
  return Array.from(groups.entries()).map(([chapter, items]) => ({
    chapter,
    items,
    includedCount: items.filter((item) => item.included).length,
  }));
});
const allChaptersCollapsed = computed(
  () =>
    groupedPoints.value.length > 0 &&
    groupedPoints.value.every((group) =>
      Boolean(collapsedChapters.value[group.chapter]),
    ),
);
function isChapterCollapsed(chapter: string) {
  if (kpSearch.value.trim()) return false;
  return Boolean(collapsedChapters.value[chapter]);
}
function toggleChapter(chapter: string) {
  collapsedChapters.value = {
    ...collapsedChapters.value,
    [chapter]: !collapsedChapters.value[chapter],
  };
}
function toggleAllChapters() {
  const nextCollapsed = !allChaptersCollapsed.value;
  const next: Record<string, boolean> = {};
  for (const group of groupedPoints.value) {
    next[group.chapter] = nextCollapsed;
  }
  collapsedChapters.value = next;
}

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
  return formatUserError(cause, fallback);
}

watch(
  () => selected.value?.id,
  () => {
    files.value = [];
    rowRecovery.value = null;
    uploadConsentRecovery.value = false;
    uploadKey.value = "";
    activeJobIds.value = [];
    activeJobs.value = [];
    jobNotice.value = "";
    failedJob.value = null;
    uploadError.value = "";
    deletePreview.value = null;
    clearSourceSearch();
    decisionError.value = "";
    collapsedChapters.value = {};
    kpSearch.value = "";
    closeKnowledgeDialog(true);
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
  uploadConsentRecovery.value = false;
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
    if (id === selected.value?.id) {
      uploadError.value = formatError(cause, "上传失败。");
      uploadConsentRecovery.value =
        (cause instanceof ApiError && /CONSENT/.test(cause.code)) ||
        uploadError.value.includes("授权");
    }
  } finally {
    uploading.value = false;
  }
}

function materialConsentGranted() {
  uploadConsentRecovery.value = false;
  uploadError.value = "";
  opNotice.value = "授权已生效，请点击“上传资料”继续。";
}

async function handleCancelJob(jobId: string) {
  if (opBusy.value) return;
  opBusy.value = true;
  uploadError.value = "";
  try {
    await cancelJob(jobId, crypto.randomUUID());
    opNotice.value = "已请求取消当前解析任务。";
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
  const courseId = selected.value?.id;
  try {
    const receipt = await retryJob(jobId, crypto.randomUUID());
    if (courseId !== selected.value?.id) return;
    failedJob.value = null;
    jobNotice.value = "";
    activeJobIds.value = Array.from(
      new Set([...activeJobIds.value, receipt.jobId]),
    );
    opNotice.value = "已重新提交资料处理任务，正在后台解析…";
    reload.value++;
  } catch (cause) {
    if (courseId !== selected.value?.id) return;
    const message = formatError(cause, "重试任务失败。");
    const material = materials.value.find((item) => item.jobId === jobId);
    if (
      material &&
      ((cause instanceof ApiError && /CONSENT/.test(cause.code)) ||
        message.includes("授权"))
    ) {
      jobNotice.value = "";
      failedJob.value = null;
      rowRecovery.value = {
        id: material.id,
        message: "原任务的授权已失效。请为当前课程确认授权后重新处理这份资料。",
        needsConsent: true,
      };
      await nextTick();
      document
        .getElementById("material-" + material.id)
        ?.scrollIntoView({ block: "center" });
    } else {
      jobNotice.value = message;
    }
  } finally {
    opBusy.value = false;
  }
}

async function handleReprocess(material: Schema["Material"]) {
  if (opBusy.value || !selected.value) return;
  opBusy.value = true;
  const courseId = selected.value.id;
  rowRecovery.value = null;

  try {
    const receipt = await reprocessMaterial(
      material.id,
      material.revision,
      selected.value.id,
      crypto.randomUUID(),
    );
    if (selected.value?.id !== courseId) return;
    if (failedJob.value?.jobId === material.jobId) {
      failedJob.value = null;
      jobNotice.value = "";
    }
    activeJobIds.value = Array.from(
      new Set([
        ...activeJobIds.value.filter((id) => id !== material.jobId),
        receipt.jobId,
      ]),
    );
    opNotice.value = `已触发重新处理「${material.fileName}」。`;
    reload.value++;
  } catch (cause) {
    if (selected.value?.id !== courseId) return;
    const message = formatError(cause, "重新处理失败。");
    rowRecovery.value = {
      id: material.id,
      message,
      needsConsent:
        (cause instanceof ApiError && /CONSENT/.test(cause.code)) ||
        message.includes("授权"),
    };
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

function openKnowledgeDialog() {
  knowledgeFormOpen.value = true;
  const dialog = knowledgeDialog.value;
  if (dialog && !dialog.open) dialog.showModal();
}

function closeKnowledgeDialog(reset = false) {
  const dialog = knowledgeDialog.value;
  if (dialog?.open) dialog.close();
  knowledgeFormOpen.value = false;
  if (reset) resetKnowledgeForm();
}

function openNewKnowledgeEditor() {
  if (editingPoint.value) resetKnowledgeForm();
  uploadError.value = "";
  openKnowledgeDialog();
}

function startKnowledgeEdit(point: Schema["KnowledgePoint"]) {
  resetKnowledgeForm();
  uploadError.value = "";
  editingPoint.value = point;
  newKpTitle.value = point.title;
  newKpChapter.value = point.chapter;
  newKpDesc.value = point.description;
  knowledgeIncluded.value = point.included;
  draftSources.value = [...point.sources];
  openKnowledgeDialog();
}

function addDraftSource(source: Schema["SourceRef"]) {
  if (
    source.valid &&
    !draftSources.value.some((item) => item.chunkId === source.chunkId)
  ) {
    draftSources.value.push(source);
    sourcesChanged.value = true;
  }
  openKnowledgeDialog();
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
    closeKnowledgeDialog(true);
    planImpact.value = impact?.reviewSuggested ? impact : null;
    opNotice.value = `已${point ? "更新" : "新增"}知识点「${saved.title}」。`;
    reload.value++;
  } catch (cause) {
    if (id === selected.value?.id) {
      uploadError.value = formatError(cause, "保存知识点失败。");
      if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
        closeKnowledgeDialog(true);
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
  const course = selected.value;
  if (!course) return;
  scopeBaseline.value = [...points.value];
  scopeRevision.value = course.revision;
  scopeConflict.value = null;
  scopeDraftIds.value = scopeBaseline.value
    .filter((item) => item.included)
    .map((item) => item.id);
  scopeEditMode.value = true;
  uploadError.value = "";
}

function sameScope(
  before: Schema["KnowledgePoint"][],
  after: Schema["KnowledgePoint"][],
) {
  const included = new Map(before.map((point) => [point.id, point.included]));
  return (
    before.length === after.length &&
    after.every((point) => included.get(point.id) === point.included)
  );
}

function reviewScopeConflict() {
  const latest = scopeConflict.value;
  if (!latest) return;
  const selectedIds = new Set(scopeDraftIds.value);
  const intended = new Map(
    scopeBaseline.value
      .filter((point) => point.included !== selectedIds.has(point.id))
      .map((point) => [point.id, selectedIds.has(point.id)]),
  );
  scopeDraftIds.value = latest.points
    .filter((point) => intended.get(point.id) ?? point.included)
    .map((point) => point.id);
  points.value = latest.points;
  scopeBaseline.value = [...latest.points];
  scopeRevision.value = latest.revision;
  scopeConflict.value = null;
  opNotice.value = "已加载最新学习范围，并保留你本次的勾选改动。请核对后保存。";
}

function toggleScopeDraft(pointId: string) {
  scopeDraftIds.value = scopeDraftIds.value.includes(pointId)
    ? scopeDraftIds.value.filter((id) => id !== pointId)
    : [...scopeDraftIds.value, pointId];
}

async function saveBulkScope() {
  const course = selected.value;
  if (!course || mockEnabled || opBusy.value || scopeConflict.value) return;
  opBusy.value = true;
  uploadError.value = "";
  planImpact.value = null;
  try {
    const [latest, latestPoints] = await Promise.all([
      getCourse(course.id),
      listKnowledge(course.id),
    ]);
    if (selected.value?.id !== course.id) return;
    if (
      latest.revision !== scopeRevision.value ||
      !sameScope(scopeBaseline.value, latestPoints)
    ) {
      scopeConflict.value = { revision: latest.revision, points: latestPoints };
      return;
    }
    const res = await updateCourse(course.id, {
      revision: scopeRevision.value,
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
      uploadError.value =
        cause instanceof ApiError && cause.code === "VERSION_CONFLICT"
          ? "课程刚刚发生变更，勾选已保留。请再次点击保存以核对最新范围。"
          : formatError(cause, "批量更新学习范围失败。");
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
  async ([id], previous, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    materials.value = [];
    const keepScope = id === previous?.[0] && scopeEditMode.value;
    if (!keepScope) {
      points.value = [];
      scopeEditMode.value = false;
      scopeDraftIds.value = [];
      scopeConflict.value = null;
    }
    error.value = "";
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
      if (
        failedJob.value &&
        !nextMaterials.some(
          (item) =>
            item.status === "failed" && item.jobId === failedJob.value?.jobId,
        )
      ) {
        failedJob.value = null;
        jobNotice.value = "";
      }
      if (!keepScope || !scopeEditMode.value) points.value = nextPoints;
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
        const failed = results
          .filter(
            (item) => item.status === "failed" || item.status === "cancelled",
          )
          .at(-1);
        if (failed) {
          failedJob.value = failed.status === "failed" ? failed : null;
          jobNotice.value = `${describeJob(failed)}：${failed.error.message}`;
        } else if (results.some((item) => item.status === "succeeded")) {
          failedJob.value = null;
          jobNotice.value = "";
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
        <ConsentAction
          v-if="!mockEnabled"
          class="tone-amber"
          purpose="material_processing"
          :courses="selected ? [selected] : []"
          >模型授权</ConsentAction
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
          formatPlanImpactReasons(planImpact.reasons).join("；")
        }}</span>
      </div>
      <RouterLink class="ep-button tone-teal" to="/plan"
        >前往复习计划</RouterLink
      >
    </div>
    <div v-for="item in activeJobs" :key="item.jobId" class="ep-actions">
      <span role="status">
        任务状态 · {{ describeJob(item) }}
        <small v-if="item.status === 'running' && item.stage === 'parse_pages'">
          · 正在读取文字或在本机识别扫描页
        </small>
      </span>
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
          id="upload-material"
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
          <div
            v-if="uploadConsentRecovery && selected"
            class="ep-banner consent-recovery-inline"
          >
            <span>补充授权后，请再次点击“上传资料”；当前已选文件会保留。</span>
            <ConsentAction
              class="tone-amber"
              purpose="material_processing"
              :courses="[selected]"
              @granted="materialConsentGranted"
            >
              创建课程授权
            </ConsentAction>
          </div>
        </form>

        <article class="ep-card materials-docs-card">
          <header class="ep-card-head">
            <h2>已上传资料</h2>
            <span class="ep-badge">{{ materials.length }} 份</span>
          </header>
          <p v-if="!materials.length && !loading" class="ep-empty">暂无资料</p>
          <ul class="ep-list materials-doc-list">
            <li
              v-for="item in materials"
              :key="item.id"
              :id="'material-' + item.id"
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
                <p
                  v-if="item.unparsedPages.length"
                  class="materials-unparsed-warning"
                  role="status"
                >
                  第
                  {{ item.unparsedPages.join("、") }}
                  页未识别到可用正文；其他已解析页面仍可阅读。
                </p>
                <div
                  v-if="rowRecovery?.id === item.id && item.status === 'failed'"
                  class="ep-banner"
                  role="status"
                >
                  {{ rowRecovery.message }}
                  <ConsentAction
                    v-if="rowRecovery.needsConsent && selected"
                    purpose="material_processing"
                    :courses="[selected]"
                    @granted="
                      rowRecovery = {
                        id: item.id,
                        message: '授权已生效，请重新处理这份资料。',
                        needsConsent: false,
                      }
                    "
                    >为当前课程补授权</ConsentAction
                  >
                </div>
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
                    {{
                      rowRecovery?.id === item.id
                        ? "重新处理这份资料"
                        : "重新处理"
                    }}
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
        <div class="knowledge-panel-top">
          <header class="ep-card-head">
            <div class="ep-row">
              <h2 class="ep-row">
                <Collection class="ep-icon" aria-hidden="true" />知识结构
              </h2>
              <span v-if="points.length" class="ep-badge">
                {{ points.filter((p) => p.included).length }} /
                {{ points.length }} 已纳入
              </span>
            </div>
            <div v-if="!mockEnabled" class="ep-actions">
              <button
                v-if="points.length && !scopeEditMode"
                type="button"
                class="ep-btn-sm tone-indigo"
                :disabled="opBusy"
                @click="startScopeEdit"
              >
                批量调整范围
              </button>
              <button
                type="button"
                class="ep-btn-sm tone-teal"
                aria-haspopup="dialog"
                :aria-expanded="knowledgeFormOpen"
                aria-controls="knowledge-editor"
                @click="openNewKnowledgeEditor"
              >
                添加知识点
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
            <p v-if="scopeConflict" role="alert">
              学习范围已有更新。请载入最新范围，核对保留的勾选后再保存。
            </p>
            <div class="ep-actions">
              <button
                v-if="scopeConflict"
                class="primary"
                type="button"
                @click="reviewScopeConflict"
              >
                载入最新范围
              </button>
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="opBusy"
                @click="scopeDraftIds = points.map((item) => item.id)"
              >
                全选
              </button>
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="opBusy"
                @click="scopeDraftIds = []"
              >
                清空
              </button>
              <button
                type="button"
                class="primary ep-btn-sm"
                :disabled="opBusy || !!scopeConflict"
                @click="saveBulkScope"
              >
                {{ opBusy ? "正在保存…" : "保存范围" }}
              </button>
              <button
                type="button"
                class="ep-btn-sm"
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
            <button
              v-if="groupedPoints.length > 1 && !kpSearch.trim()"
              type="button"
              class="ep-btn-sm kp-collapse-all"
              @click="toggleAllChapters"
            >
              {{ allChaptersCollapsed ? "展开全部章节" : "折叠全部章节" }}
            </button>
          </div>
        </div>
        <div class="knowledge-scroll-body">
          <p v-if="!points.length && !loading" class="ep-empty">暂无知识点</p>
          <p v-else-if="!filteredPoints.length" class="ep-empty">
            没有匹配的知识点
          </p>
          <div v-else class="kp-chapters">
            <section
              v-for="group in groupedPoints"
              :key="group.chapter"
              class="kp-chapter-group"
            >
              <button
                type="button"
                class="kp-chapter-header"
                :aria-expanded="!isChapterCollapsed(group.chapter)"
                @click="toggleChapter(group.chapter)"
              >
                <ArrowDown
                  class="ep-icon kp-chapter-chevron"
                  :class="{ 'is-collapsed': isChapterCollapsed(group.chapter) }"
                  aria-hidden="true"
                />
                <span class="kp-chapter-title">{{ group.chapter }}</span>
                <span class="kp-chapter-count">
                  已纳入 {{ group.includedCount }} / {{ group.items.length }}
                </span>
              </button>
              <ul
                v-show="!isChapterCollapsed(group.chapter)"
                class="ep-list kp-chapter-list"
              >
                <li
                  v-for="point in group.items"
                  :key="point.id"
                  class="materials-knowledge-row"
                  :data-included="point.included"
                >
                  <input
                    v-if="!mockEnabled && scopeEditMode"
                    type="checkbox"
                    class="scope-checkbox"
                    :aria-label="'纳入复习范围：' + point.title"
                    :checked="scopeDraftIds.includes(point.id)"
                    @change="toggleScopeDraft(point.id)"
                  />
                  <span
                    v-else
                    class="review-check"
                    :data-checked="point.included"
                    ><Check
                      v-if="point.included"
                      class="ep-icon"
                      aria-hidden="true"
                  /></span>
                  <div class="kp-row-content">
                    <div class="kp-row-top">
                      <div class="kp-row-title-wrap">
                        <strong class="kp-row-title">{{ point.title }}</strong>
                        <span
                          class="kp-row-state"
                          :data-state="point.included ? 'ready' : 'excluded'"
                          >{{ point.included ? "已纳入" : "未纳入" }}</span
                        >
                      </div>
                      <div v-if="!mockEnabled" class="kp-row-actions">
                        <button
                          type="button"
                          class="kp-ghost-btn"
                          :disabled="opBusy"
                          @click="toggleIncluded(point)"
                        >
                          {{ point.included ? "移出范围" : "纳入范围" }}
                        </button>
                        <button
                          type="button"
                          class="kp-ghost-btn"
                          :disabled="opBusy"
                          @click="startKnowledgeEdit(point)"
                        >
                          编辑
                        </button>
                      </div>
                    </div>
                    <p
                      v-if="point.description"
                      class="kp-row-desc"
                      :title="point.description"
                    >
                      {{ point.description }}
                    </p>
                    <div v-if="point.sources.length" class="kp-row-sources">
                      <template
                        v-for="source in point.sources"
                        :key="source.chunkId"
                      >
                        <RouterLink
                          v-if="source.valid"
                          class="kp-source-chip"
                          :to="{
                            path: '/learning',
                            query: {
                              material: source.materialId,
                              page: source.page,
                              ...(mockEnabled ? {} : { chunk: source.chunkId }),
                            },
                          }"
                          ><Document class="ep-icon" aria-hidden="true" />{{
                            source.fileName
                          }}
                          · P.{{ source.page }}</RouterLink
                        >
                        <span v-else class="kp-source-chip is-invalid"
                          >来源已失效 · P.{{ source.page }}</span
                        >
                      </template>
                    </div>
                  </div>
                </li>
              </ul>
            </section>
          </div>
        </div>
      </article>
    </div>

    <dialog
      v-if="!mockEnabled"
      ref="knowledgeDialog"
      class="ep-dialog knowledge-dialog"
      aria-labelledby="knowledge-editor-title"
      @close="knowledgeFormOpen = false"
      @click.self="!opBusy && closeKnowledgeDialog()"
    >
      <form
        id="knowledge-editor"
        class="ep-fields knowledge-dialog-form"
        @submit.prevent="saveKnowledgePoint"
      >
        <header class="ep-card-head">
          <h2 id="knowledge-editor-title">
            {{ editingPoint ? "编辑知识点" : "新增手动知识点" }}
          </h2>
          <button
            type="button"
            class="kp-dialog-close"
            aria-label="关闭窗口"
            :disabled="opBusy"
            @click="closeKnowledgeDialog()"
          >
            <Close class="ep-icon" aria-hidden="true" />
          </button>
        </header>
        <p v-if="uploadError" class="ep-error" role="alert">
          {{ uploadError }}
        </p>
        <label
          >知识点标题<input v-model="newKpTitle" maxlength="120" required
        /></label>
        <label>章节<input v-model="newKpChapter" maxlength="120" /></label>
        <label
          >说明（可留空）<textarea
            v-model="newKpDesc"
            rows="3"
            maxlength="2000"
          />
        </label>
        <label
          ><input v-model="knowledgeIncluded" type="checkbox" />
          纳入复习范围</label
        >
        <div v-if="draftSources.length" class="ep-fields">
          <span class="ep-muted">已关联来源（{{ draftSources.length }}）</span>
          <ul class="ep-list">
            <li
              v-for="source in draftSources"
              :key="source.chunkId"
              class="ep-row-card ep-card-head"
            >
              <span>
                {{ source.fileName }} · P.{{ source.page
                }}<span v-if="!source.valid"> · 已失效</span>
              </span>
              <button
                type="button"
                class="ep-btn-sm tone-danger"
                :disabled="opBusy"
                @click="removeDraftSource(source.chunkId)"
              >
                移除引用
              </button>
            </li>
          </ul>
        </div>
        <div class="ep-actions">
          <button
            type="submit"
            class="primary"
            :disabled="opBusy || !newKpTitle.trim()"
          >
            {{ editingPoint ? "保存知识点" : "添加手动知识点" }}
          </button>
          <button
            type="button"
            :disabled="opBusy"
            @click="closeKnowledgeDialog(true)"
          >
            取消
          </button>
        </div>
      </form>
    </dialog>

    <article v-else-if="!coursesLoading && !coursesError" class="ep-card">
      <h2>先选择一门课程</h2>
      <div class="ep-actions">
        <RouterLink class="ep-button primary" to="/courses"
          >前往我的课程</RouterLink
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
  grid-template-columns: clamp(320px, 32%, 400px) minmax(0, 1fr);
  gap: 20px;
  margin-top: 16px;
  align-items: stretch;
}
.materials-column {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  min-height: 0;
}
.materials-column > .ep-card {
  margin-top: 0;
}
.materials-docs-card {
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.materials-docs-card .materials-doc-list {
  margin-top: 0;
}
.materials-drop {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  border: 1px dashed color-mix(in srgb, var(--accent) 46%, var(--line));
  padding: var(--space-4);
  transition:
    background var(--ease),
    border-color var(--ease);
  border-radius: var(--radius-panel);
  background: var(--surface-alt);
}
.materials-drop.is-dragging {
  box-shadow: inset 0 0 0 1px var(--accent);
  background: var(--soft);
  border-color: var(--accent);
}
.materials-drop strong,
.materials-drop .ep-muted {
  display: block;
}
.materials-drop .ep-muted {
  font-size: var(--text-caption);
}
.materials-drop .ep-metric-icon {
  width: 42px;
  height: 42px;
  border-radius: var(--radius-panel);
}
.materials-doc-list {
  gap: 0;
  margin-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.materials-doc-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  align-items: start;
  gap: var(--space-3);
  padding: 14px 0;
  border-bottom: 1px solid var(--line-soft);
}
.materials-doc-row:last-child {
  border-bottom: 0;
}
.pdf-badge {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-control);
  display: grid;
  place-items: center;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-caption);
  font-weight: 800;
}
.materials-doc-main {
  overflow-wrap: anywhere;
  min-width: 0;
}
.materials-doc-main .ep-actions {
  margin-top: 7px;
}
.materials-choice {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-3);
  align-items: start;
  padding: 14px;
  margin-top: auto;
}
.materials-choice p {
  margin: 5px 0;
  color: var(--muted);
  font-size: var(--text-caption);
}
.materials-choice .ep-actions {
  margin-top: 10px;
}
.materials-knowledge {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.knowledge-panel-top {
  flex: none;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line-soft);
}
.knowledge-scroll-body {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: thin;
  padding-top: 10px;
  padding-right: 4px;
}
.kp-chapters {
  display: grid;
  gap: 10px;
}
.kp-chapter-group {
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-control);
  background: var(--surface);
  overflow: hidden;
}
.kp-chapter-header {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 38px;
  padding: 7px 12px;
  border: 0;
  border-radius: 0;
  background: var(--surface-alt);
  color: var(--ink);
  text-align: left;
  justify-content: flex-start;
  font-size: var(--text-ui);
  font-weight: 620;
}
.kp-chapter-header:hover {
  background: color-mix(in srgb, var(--accent) 6%, var(--surface-alt));
}
.kp-chapter-chevron {
  color: var(--muted);
  transition: transform var(--ease);
}
.kp-chapter-chevron.is-collapsed {
  transform: rotate(-90deg);
}
.kp-chapter-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kp-chapter-count {
  flex: none;
  font-size: var(--text-caption);
  font-weight: 500;
  color: var(--muted);
}
.kp-chapter-list {
  gap: 0;
  margin-top: 0;
}
.materials-knowledge-row {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  padding: 10px 14px;
  border-block-start: 1px solid var(--line-soft);
  overflow-wrap: anywhere;
  transition: background var(--ease);
}
.materials-knowledge-row:hover {
  background: color-mix(in srgb, var(--surface-alt) 70%, transparent);
}
.materials-knowledge-row[data-included="false"] .kp-row-title {
  color: var(--muted);
}
.review-check {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  margin-top: 2px;
  background: var(--surface-alt);
}
.review-check .ep-icon {
  width: 13px;
  height: 13px;
}
.review-check[data-checked="true"] {
  background: var(--positive);
  color: #ffffff;
  border-color: transparent;
}
.kp-row-content {
  min-width: 0;
  display: grid;
  gap: 4px;
}
.kp-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.kp-row-title-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.kp-row-title {
  font-size: var(--text-body);
  line-height: 1.4;
}
.kp-row-state {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  white-space: nowrap;
}
.kp-row-state[data-state="ready"] {
  color: var(--positive);
  background: var(--positive-soft);
}
.kp-row-state[data-state="excluded"] {
  color: var(--muted);
  background: var(--surface-alt);
}
.kp-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex: none;
}
.kp-ghost-btn {
  min-height: 26px !important;
  padding: 2px 8px !important;
  border-color: transparent !important;
  background: transparent !important;
  color: var(--muted) !important;
  font-size: var(--text-caption) !important;
  font-weight: 500 !important;
}
.kp-ghost-btn:not(:disabled):hover {
  color: var(--accent) !important;
  background: var(--soft) !important;
}
.kp-row-desc {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-ui);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.kp-row-sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
}
.kp-source-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
  color: var(--accent);
  font-size: var(--text-caption);
  font-weight: 500;
  text-decoration: none;
  line-height: 1.4;
  transition:
    background var(--ease),
    border-color var(--ease);
}
.kp-source-chip:hover {
  background: var(--soft);
  border-color: var(--soft-line);
}
.kp-source-chip .ep-icon {
  width: 13px;
  height: 13px;
}
.kp-source-chip.is-invalid {
  color: var(--muted);
  cursor: default;
}
.materials-scope-bar {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.scope-checkbox {
  width: 17px;
  height: 17px;
  margin-top: 3px;
  accent-color: var(--accent-fill);
  cursor: pointer;
}
.materials-kp-filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}
.materials-kp-filter input {
  flex: 1 1 180px;
  min-height: 34px;
  padding: 5px 10px;
}
.kp-filter-tabs {
  flex: none;
}
.kp-collapse-all {
  color: var(--muted);
}
.knowledge-dialog {
  width: min(560px, calc(100vw - 32px));
}
.knowledge-dialog-form {
  padding: var(--space-6);
}
.kp-dialog-close {
  min-height: 32px !important;
  width: 32px;
  padding: 0 !important;
  border-color: transparent !important;
  background: transparent !important;
  color: var(--muted) !important;
}
.kp-dialog-close:hover {
  color: var(--ink) !important;
  background: var(--surface-alt) !important;
}
.materials-search {
  margin-top: 20px;
}
.ep-row-card .ep-actions {
  margin-top: 7px;
}
.ep-row-card .ep-icon {
  color: var(--accent);
}
@media (min-width: 971px) and (min-height: 620px) {
  .materials-grid {
    height: clamp(560px, calc(100dvh - 188px), 840px);
  }
  .materials-column {
    overflow-y: auto;
    scrollbar-width: thin;
    padding-right: 2px;
  }
  .materials-knowledge {
    height: 100%;
    overflow: hidden;
  }
}
@media (max-width: 970px) {
  .materials-grid {
    grid-template-columns: 1fr;
    height: auto;
  }
  .knowledge-scroll-body {
    overflow: visible;
    padding-right: 0;
  }
}
</style>
