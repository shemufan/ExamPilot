<script setup lang="ts">
import {
  Aim,
  ArrowDown,
  Close,
  Collection,
  Document,
  UploadFilled,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import KnowledgeText from "./KnowledgeText.vue";
import KnowledgeDelete from "./KnowledgeDelete.vue";
import { useRoute, useRouter } from "vue-router";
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
import { useDraftGuard } from "../../workspace/useDraftGuard";
import { showToast } from "../../workspace/toast";
import ConsentAction from "../consents/ConsentAction.vue";
import {
  cancelJob,
  confirmDeleteMaterial,
  createKnowledgePoint,
  notifyJobSubmitted,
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
  refresh: loadCourses,
  loading: coursesLoading,
  error: coursesError,
} = useCourses();
const materials = ref<Schema["Material"][]>([]);
const router = useRouter();
const route = useRoute();
const editorError = ref("");
const editConflict = ref<Schema["KnowledgePoint"]>();
const pointNotice = ref("");
function sourceLabel(source: Schema["SourceRef"]) {
  return source.fileName.replace(/\.pdf$/i, "") + " P" + source.page;
}
function deletedPoint(p: Schema["KnowledgePoint"]) {
  if (p.courseId !== selected.value?.id) return;
  points.value = points.value.filter((item) => item.id !== p.id);
  pointNotice.value = "已删除「" + p.title + "」。已有计划保持不变。";
  showToast("已删除知识点「" + p.title + "」");
}
function updatedPoint(p: Schema["KnowledgePoint"], message: string) {
  if (p.courseId !== selected.value?.id) return;
  points.value = points.value.map((item) => (item.id === p.id ? p : item));
  pointNotice.value = message;
  showToast(message);
}
const knowledgeDialog = ref<HTMLDialogElement>();
const knowledgeSearchTarget = ref<HTMLElement>();
function focusEditor() {
  void nextTick(() => {
    const dialog = knowledgeDialog.value;
    if (!knowledgeFormOpen.value || !dialog || dialog.open) return;
    dialog.showModal();
    dialog.querySelector("input")?.focus({ preventScroll: true });
  });
}
function closeEditor() {
  knowledgeDialog.value?.close();
  resetKnowledgeForm();
  knowledgeFormOpen.value = false;
  editorError.value = "";
  editConflict.value = undefined;
}
function toggleEditor() {
  if (knowledgeFormOpen.value) {
    if (!knowledgeDirty() || window.confirm("放弃未保存的修改？"))
      closeEditor();
    return;
  }
  knowledgeFormOpen.value = true;
  pointNotice.value = "";
  focusEditor();
}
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
    if (selected.value?.id === course.id) {
      void router.push({
        path: "/learning",
        query: { course: course.id },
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
const knowledgeFormOpen = ref(false);

const deletePreview = ref<Schema["DeletePreview"] | null>(null);
const deleteKey = ref("");
const opBusy = ref(false);
const opNotice = ref("");
const planImpact = ref<Schema["PlanImpact"] | null>(null);
const kpSearch = ref("");
const legacyPoints = computed(() => points.value.filter((p) => !p.included));
const shownPoints = computed(() => points.value.filter((p) => p.included));
const sourceFilter = ref("");
const collapsedChapters = ref<Record<string, boolean>>({});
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
    groupedPoints.value.every((group) => isChapterCollapsed(group.chapter)),
);
function isChapterCollapsed(chapter: string) {
  if (kpSearch.value.trim()) return false;
  return collapsedChapters.value[chapter] === true;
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

const readyFiles = computed(
  () =>
    new Map(
      materials.value
        .filter((m) => m.status === "ready")
        .map((m) => [m.id, m.fileName]),
    ),
);
function sourceIds(point: Schema["KnowledgePoint"]) {
  return new Set(
    point.sources
      .filter((s) => s.valid && readyFiles.value.has(s.materialId))
      .map((s) => s.materialId),
  );
}
const sources = computed(() => {
  const counts = new Map<string, number>();
  const files = new Map(readyFiles.value);
  for (const p of shownPoints.value) {
    const ids = sourceIds(p);
    if (!ids.size) ids.add("unlinked");
    for (const id of ids) counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  if (counts.has("unlinked")) files.set("unlinked", "无资料来源");
  return [
    { id: "", name: "全部资料", count: shownPoints.value.length },
    ...Array.from(files, ([id, name]) => ({
      id,
      name: name.replace(/\.pdf$/i, ""),
      count: counts.get(id) ?? 0,
    })),
  ];
});
watch(sources, (items) => {
  if (!loading.value && !items.some((item) => item.id === sourceFilter.value))
    sourceFilter.value = "";
});
function matchesSource(point: Schema["KnowledgePoint"]) {
  const id = sourceFilter.value;
  if (!id) return true;
  const ids = sourceIds(point);
  return id === "unlinked" ? ids.size === 0 : ids.has(id);
}
const filteredPoints = computed(() => {
  const term = kpSearch.value.trim().toLowerCase();
  return shownPoints.value.filter((point) => {
    if (!matchesSource(point)) return false;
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
  refreshQueue();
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
    collapsedChapters.value = {};
    kpSearch.value = "";
    sourceFilter.value = "";
    jobDetails.value = {};
    fileErrors.value.clear();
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
    closeEditor();
    pointNotice.value = "";
    opNotice.value = "";
    if (fileInput.value) fileInput.value.value = "";
  },
  { flush: "sync" },
);
const uploadConsent = ref<InstanceType<typeof ConsentAction>>();
const knowledgeDirty = () => {
  const old = editingPoint.value;
  return (
    newKpTitle.value !== (old?.title ?? "") ||
    newKpChapter.value !== (old?.chapter ?? "未分类") ||
    newKpDesc.value !== (old?.description ?? "") ||
    sourcesChanged.value
  );
};
useDraftGuard(
  () => !!files.value.length || knowledgeDirty(),
  "已选文件或知识点修改尚未提交，确定放弃并离开吗？",
);
const checkingFiles = ref(false);
const fileErrors = ref(new Map<File, string>());
const validFiles = computed(() =>
  files.value.filter((file) => !fileErrors.value.has(file)).slice(0, 5),
);
const jobDetails = ref<Record<string, Schema["Job"]>>({});
const hashes = new WeakMap<File, string>();
async function setFiles(selection: FileList | null) {
  if (!selection?.length || uploading.value || checkingFiles.value) return;
  const course = selected.value?.id;
  const queue = [...files.value, ...Array.from(selection)];
  if (fileInput.value) fileInput.value.value = "";
  const problems = new Map<File, string>();
  const seen = new Set<string>();
  checkingFiles.value = true;
  try {
    for (const file of queue) {
      if (course !== selected.value?.id) return;
      if (!file.size || file.size > 20 * 1024 * 1024) {
        problems.set(file, "文件为空或超过 20 MiB");
        continue;
      }
      try {
        let digest = hashes.get(file);
        if (!digest) {
          const bytes = await file.arrayBuffer();
          if (new TextDecoder().decode(bytes.slice(0, 5)) !== "%PDF-")
            throw Error();
          digest = Array.from(
            new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
          ).join(".");
          const pdf = await import("pdfjs-dist");
          pdf.GlobalWorkerOptions.workerSrc = (
            await import("pdfjs-dist/build/pdf.worker.min.mjs?url")
          ).default;
          const loading = pdf.getDocument({
            data: bytes,
          });
          try {
            const doc = await loading.promise;
            if (doc.numPages > 50) {
              problems.set(file, "超过 50 页");
              continue;
            }
          } finally {
            await loading.destroy();
          }
          hashes.set(file, digest);
        }
        if (seen.has(digest)) problems.set(file, "队列内重复");
        seen.add(digest);
      } catch {
        problems.set(file, "无效或受密码保护的 PDF");
      }
    }
    if (course !== selected.value?.id) return;
    files.value = queue;
    fileErrors.value = problems;
    uploadKey.value = crypto.randomUUID();
    uploadError.value = "";
  } finally {
    checkingFiles.value = false;
  }
}
function selectFiles(event: Event) {
  void setFiles((event.target as HTMLInputElement).files);
}
function refreshQueue() {
  const seen = new Set<string>();
  for (const file of files.value) {
    const hash = hashes.get(file);
    if (!hash) continue;
    if (seen.has(hash)) fileErrors.value.set(file, "队列内重复");
    else fileErrors.value.delete(file);
    seen.add(hash);
  }
}
function dropFiles(event: DragEvent) {
  dragging.value = false;
  if (uploading.value || !event.dataTransfer?.files.length) return;
  if (fileInput.value) fileInput.value.value = "";
  setFiles(event.dataTransfer.files);
}
async function upload() {
  const id = selected.value?.id;
  if (!id || !validFiles.value.length || uploading.value || checkingFiles.value)
    return;
  uploading.value = true;
  uploadError.value = "";
  jobNotice.value = "";
  failedJob.value = null;
  uploadConsentRecovery.value = false;
  try {
    const batch = validFiles.value;
    const receipt = await uploadDocuments(id, batch, uploadKey.value);
    notifyJobSubmitted();
    if (id !== selected.value?.id) return;
    if (fileInput.value) fileInput.value.value = "";
    files.value = files.value.filter((f) => !batch.includes(f));
    uploadKey.value = crypto.randomUUID();
    activeJobIds.value = Array.from(
      new Set([
        ...activeJobIds.value,
        ...receipt.jobs.map((item) => item.jobId),
      ]),
    );
    showToast(`已提交 ${batch.length} 份资料，正在后台解析`);
    reload.value++;
  } catch (cause) {
    if (id === selected.value?.id) {
      uploadError.value = formatError(cause, "上传失败。");
      uploadConsentRecovery.value =
        (cause instanceof ApiError && /CONSENT/.test(cause.code)) ||
        uploadError.value.includes("授权");
      if (uploadConsentRecovery.value) {
        uploadError.value = "";
        uploadConsent.value?.open();
      }
    }
  } finally {
    uploading.value = false;
  }
}

function materialConsentGranted() {
  uploadConsentRecovery.value = false;
  uploadError.value = "";
  opNotice.value = files.value.length
    ? "授权已生效，可继续上传。"
    : "授权已生效。";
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
    const materialId = deletePreview.value.resourceId;
    const editingAffected = editingPoint.value?.sources.some(
      (s) => s.materialId === materialId,
    );
    if (
      editingAffected &&
      knowledgeDirty() &&
      !window.confirm(
        "这份资料关联了正在编辑的知识点。继续删除将放弃未保存的修改，确定继续吗？",
      )
    )
      return;
    const res = await confirmDeleteMaterial(
      materialId,
      deletePreview.value.deleteToken,
      deleteKey.value,
    );
    if (sourceFilter.value === materialId) sourceFilter.value = "";
    if (editingAffected) closeEditor();
    else
      draftSources.value = draftSources.value.filter(
        (s) => s.materialId !== materialId,
      );
    clearSourceSearch();
    deletePreview.value = null;
    planImpact.value = res.planImpact.reviewSuggested ? res.planImpact : null;
    opNotice.value = `资料已删除（受影响任务 ${res.counts.affectedTasks} 项）。`;
    showToast("资料已删除");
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
  draftSources.value = [];
  sourcesChanged.value = false;
  pendingKnowledgeCreate = null;
}

function startKnowledgeEdit(point: Schema["KnowledgePoint"]) {
  if (knowledgeDirty() && !window.confirm("放弃未保存的知识点修改？")) return;
  knowledgeFormOpen.value = true;
  resetKnowledgeForm();
  editorError.value = "";
  editConflict.value = undefined;
  pointNotice.value = "";
  focusEditor();
  editingPoint.value = point;
  newKpTitle.value = point.title;
  newKpChapter.value = point.chapter;
  newKpDesc.value = point.description;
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
  focusEditor();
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
  editorError.value = "";
  const point = editingPoint.value;
  const fields = {
    title: newKpTitle.value.trim(),
    chapter: newKpChapter.value.trim() || "未分类",
    description: newKpDesc.value.trim(),
    included: true,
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
    closeEditor();
    planImpact.value = impact?.reviewSuggested ? impact : null;
    kpSearch.value = "";
    if (!matchesSource(saved)) sourceFilter.value = "";
    if (point) updatedPoint(saved, "已保存「" + saved.title + "」。");
    else {
      points.value = [saved, ...points.value];
      pointNotice.value = "已新增「" + saved.title + "」。";
      showToast("已新增知识点「" + saved.title + "」");
    }
    await loadCourses();
  } catch (cause) {
    if (id === selected.value?.id) {
      editorError.value = formatError(cause, "保存知识点失败。");
      if (
        cause instanceof ApiError &&
        cause.code === "VERSION_CONFLICT" &&
        point
      ) {
        const current = await listKnowledge(id).catch(() => undefined);
        if (id === selected.value?.id && current) {
          points.value = current;
          editConflict.value = current.find((p) => p.id === point.id);
        }
      }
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
  async ([id], _previous, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    materials.value = [];
    points.value = [];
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
      for (const item of nextMaterials.filter(
        (m) => m.status === "failed" && m.jobId && !jobDetails.value[m.jobId],
      )) {
        const id = item.jobId;
        if (id)
          void getJob(id)
            .then((job) => {
              if (active) jobDetails.value[id] = job;
            })
            .catch(() => {});
      }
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
      points.value = nextPoints;
      if (
        route.query.edit &&
        route.query.course === id &&
        !knowledgeFormOpen.value
      ) {
        const target = nextPoints.find((p) => p.id === route.query.edit);
        if (target?.included) startKnowledgeEdit(target);
        else pointNotice.value = "未找到待编辑的知识点，请核对课程。";
        void router.replace({ query: { course: id } });
      }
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
        const calls = await Promise.allSettled(ids.map((id) => getJob(id)));
        const results = calls.flatMap((r) =>
          r.status === "fulfilled" ? [r.value] : [],
        );
        if (active)
          for (const item of results) jobDetails.value[item.jobId] = item;
        if (!results.length) throw Error("无法读取处理进度，正在重试。");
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
        if (activeJobs.value.length > 0 || results.length < ids.length) {
          timer = setTimeout(tick, 2000);
        }
      } catch (cause) {
        if (active) {
          jobNotice.value = formatError(cause, "读取进度失败，正在重试。");
          timer = setTimeout(tick, 5000);
        }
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
          ref="uploadConsent"
          :action="
            files.length ? '上传 ' + files.length + ' 份资料' : undefined
          "
          :request-key="uploadKey"
          @granted="materialConsentGranted"
          @proceed="upload"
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
            @change="
              router.replace({
                path: '/materials',
                query: { course: String($event) },
              })
            "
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
        将影响 {{ deletePreview.counts.knowledgePoints }} 个知识点及计划任务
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
              ><span class="ep-muted"
                >每批最多 5 份 PDF · 每份 ≤ 20 MiB · ≤ 50 页</span
              >
            </div>
            <button
              type="button"
              class="tone-teal"
              :disabled="uploading || checkingFiles"
              @click="fileInput?.click()"
            >
              选择 PDF
            </button>
            <input
              ref="fileInput"
              type="file"
              accept=".pdf,application/pdf"
              multiple
              :disabled="uploading || checkingFiles"
              @change="selectFiles"
              hidden
            />
          </div>
          <div v-if="files.length" class="ep-card-head">
            <small class="ep-muted">待上传资料 {{ files.length }} / 5</small>
            <button
              type="button"
              class="ep-btn-sm tone-danger"
              :disabled="uploading || checkingFiles"
              @click="clearSelectedFiles"
            >
              清空已选
            </button>
          </div>
          <ul
            v-if="files.length"
            class="ep-list ep-scroll-list"
            aria-label="待上传文件"
          >
            <li
              v-for="(file, index) in files"
              :key="file.name + '-' + index"
              class="ep-row-card ep-card-head"
            >
              <span>
                <strong>{{ file.name }}</strong>
                <small class="ep-muted">
                  · {{ formatFileSize(file.size) }} ·
                  {{
                    fileErrors.get(file) ||
                    (!validFiles.includes(file)
                      ? "等待下一批"
                      : materials.some((m) => m.fileName === file.name)
                        ? "有同名资料，请核对"
                        : "待上传")
                  }}</small
                >
              </span>
              <button
                type="button"
                class="ep-btn-sm tone-danger"
                :disabled="uploading || checkingFiles"
                @click="removeSelectedFile(index)"
              >
                移除
              </button>
            </li>
          </ul>
          <button
            class="primary"
            type="submit"
            :disabled="uploading || checkingFiles || !validFiles.length"
          >
            {{
              checkingFiles
                ? "正在检查文件…"
                : uploading
                  ? "正在提交…"
                  : files.length
                    ? "上传有效资料（" + validFiles.length + " 份）"
                    : "上传资料"
            }}
          </button>
          <p v-if="uploadError" class="ep-error" role="alert">
            {{ uploadError }}
          </p>
          <div
            v-if="uploadConsentRecovery && selected"
            class="ep-banner consent-recovery-inline"
          >
            <span>已保留选择，可授权后直接上传。</span
            ><button type="button" @click="uploadConsent?.open()">
              创建课程授权
            </button>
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
                <p
                  v-if="
                    item.jobId &&
                    jobDetails[item.jobId] &&
                    item.status !== 'ready'
                  "
                  class="ep-muted"
                >
                  {{ describeJob(jobDetails[item.jobId]) }}
                  {{ jobDetails[item.jobId].error?.message }}
                  <button
                    v-if="jobDetails[item.jobId].canRetry"
                    :disabled="opBusy"
                    @click="handleRetryJob(item.jobId)"
                  >
                    仅重试这份
                  </button>
                </p>
                <div v-if="item.status === 'ready'" class="ep-actions">
                  <small
                    >关联
                    {{ sources.find((s) => s.id === item.id)?.count ?? 0 }}
                    个知识点</small
                  ><RouterLink
                    :to="{
                      path: '/learning',
                      query: { course: selected.id, material: item.id },
                    }"
                    >继续阅读</RouterLink
                  >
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
                  <template
                    v-for="(number, idx) in item.unparsedPages"
                    :key="number"
                    ><template v-if="idx > 0">、</template
                    ><RouterLink
                      :to="{
                        path: '/learning',
                        query: {
                          course: selected.id,
                          material: item.id,
                          page: number,
                        },
                      }"
                      >{{ number }}</RouterLink
                    ></template
                  >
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
                    :to="{
                      path: '/learning',
                      query: { course: selected?.id, material: item.id },
                    }"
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
                  decision === "deferred"
                    ? "诊断已暂缓"
                    : decision === "participating"
                      ? "测评进行中"
                      : decision === "skipped"
                        ? "已跳过本次诊断"
                        : decision === "completed"
                          ? "已有测评记录"
                          : "资料已就绪"
                }}
              </h3>
              <p v-if="decision === 'undecided'">
                诊断可帮助定位薄弱点。跳过不影响掌握度或计划生成。
              </p>
              <div class="ep-actions">
                <button
                  v-if="decision === 'undecided'"
                  type="button"
                  class="tone-teal"
                  :disabled="decisionBusy"
                  @click="chooseDiagnostic('deferred')"
                >
                  先阅读，稍后决定
                </button>
                <RouterLink
                  v-else
                  class="ep-button tone-teal"
                  :to="{
                    path: '/learning',
                    query: { course: selected?.id },
                  }"
                  >继续阅读</RouterLink
                >
                <button
                  v-if="decision === 'undecided'"
                  type="button"
                  class="tone-amber"
                  :disabled="decisionBusy"
                  @click="chooseDiagnostic('skipped')"
                >
                  跳过本次诊断
                </button>
                <RouterLink
                  class="ep-button primary"
                  :to="{ path: '/assessment', query: { course: selected?.id } }"
                  >{{
                    decision === "completed" ? "查看测评" : "参加诊断"
                  }}</RouterLink
                >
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
              <span v-if="shownPoints.length" class="ep-badge">
                {{ shownPoints.length }} 项
              </span>
            </div>
            <div v-if="!mockEnabled" class="ep-actions">
              <button
                type="button"
                class="ep-btn-sm tone-teal"
                aria-haspopup="dialog"
                :aria-expanded="knowledgeFormOpen"
                aria-controls="knowledge-editor"
                :disabled="opBusy"
                @click="toggleEditor"
              >
                {{ knowledgeFormOpen ? "收起编辑器" : "添加知识点" }}
              </button>
            </div>
          </header>
          <p v-if="pointNotice" role="status" class="ep-banner">
            {{ pointNotice }}
          </p>
          <div v-if="shownPoints.length" class="materials-kp-filter">
            <input
              v-model="kpSearch"
              type="search"
              class="ep-control"
              aria-label="筛选知识点或章节"
              placeholder="筛选知识点或章节…"
            />
            <small class="ep-muted">{{ filteredPoints.length }} 个知识点</small>
            <button
              v-if="groupedPoints.length > 1 && !kpSearch.trim()"
              type="button"
              class="ep-btn-sm kp-collapse-all"
              @click="toggleAllChapters"
            >
              {{ allChaptersCollapsed ? "展开全部章节" : "折叠全部章节" }}
            </button>
          </div>
          <div
            v-if="shownPoints.length"
            class="kp-sources"
            role="group"
            aria-label="按资料来源筛选知识点"
          >
            <button
              v-for="item in sources"
              :key="item.id"
              type="button"
              :aria-pressed="sourceFilter === item.id"
              :title="item.name"
              @click="sourceFilter = item.id"
            >
              <span>{{ item.name }}</span
              ><small>{{ item.count }}</small>
            </button>
          </div>
        </div>
        <div class="knowledge-scroll-body">
          <p v-if="!shownPoints.length && !loading" class="ep-empty">
            暂无知识点
          </p>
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
                :disabled="!!kpSearch.trim()"
                @click="toggleChapter(group.chapter)"
              >
                <ArrowDown
                  class="ep-icon kp-chapter-chevron"
                  :class="{ 'is-collapsed': isChapterCollapsed(group.chapter) }"
                  aria-hidden="true"
                />
                <span class="kp-chapter-title">{{ group.chapter }}</span>
                <span class="kp-chapter-count">
                  {{ group.items.length }} 项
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
                >
                  <div class="kp-row-content">
                    <div class="kp-row-top">
                      <div class="kp-row-title-wrap">
                        <strong class="kp-row-title">{{ point.title }}</strong>
                      </div>
                      <div v-if="!mockEnabled" class="kp-row-actions">
                        <button
                          type="button"
                          class="kp-ghost-btn"
                          :disabled="opBusy || editingPoint?.id === point.id"
                          @click="startKnowledgeEdit(point)"
                        >
                          编辑
                        </button>
                        <KnowledgeDelete
                          :point="point"
                          :disabled="opBusy || editingPoint?.id === point.id"
                          @deleted="deletedPoint"
                        />
                      </div>
                    </div>
                    <KnowledgeText
                      v-if="point.description"
                      class="kp-row-desc"
                      :text="point.description"
                    />
                    <div v-if="point.sources.length" class="kp-row-sources">
                      <template
                        v-for="source in point.sources"
                        :key="source.chunkId"
                      >
                        <RouterLink
                          v-if="source.valid"
                          class="kp-source-chip"
                          :title="source.fileName"
                          :to="{
                            path: '/learning',
                            query: {
                              course: selected?.id,
                              material: source.materialId,
                              page: source.page,
                              ...(mockEnabled ? {} : { chunk: source.chunkId }),
                            },
                          }"
                          ><Document class="ep-icon" aria-hidden="true" />{{
                            sourceLabel(source)
                          }}</RouterLink
                        >
                        <span v-else class="kp-source-chip is-invalid"
                          >{{ sourceLabel(source) }} · 已失效</span
                        >
                      </template>
                    </div>
                  </div>
                </li>
              </ul>
            </section>
          </div>
          <details v-if="legacyPoints.length && !mockEnabled" class="kp-legacy">
            <summary>旧版已移除的记录 · {{ legacyPoints.length }}</summary>
            <p class="ep-muted">
              这些记录已不参与复习。可逐条确认，从服务器永久删除。
            </p>
            <div
              class="kp-footer"
              v-for="point in legacyPoints"
              :key="point.id"
            >
              <span>{{ point.title }}</span
              ><KnowledgeDelete
                :point="point"
                :disabled="opBusy"
                @deleted="deletedPoint"
              />
            </div>
          </details>
        </div>
      </article>
    </div>

    <article v-else-if="!coursesLoading && !coursesError" class="ep-card">
      <h2>先选择一门课程</h2>
      <div class="ep-actions">
        <RouterLink class="ep-button primary" to="/courses"
          >前往我的课程</RouterLink
        >
      </div>
    </article>
    <dialog
      class="knowledge-dialog ep-dialog"
      ref="knowledgeDialog"
      aria-labelledby="kp-title"
      @cancel.prevent="!opBusy && toggleEditor()"
      @click.self="!opBusy && toggleEditor()"
    >
      <form
        v-if="!mockEnabled"
        v-show="knowledgeFormOpen"
        id="knowledge-editor"
        class="ep-fields knowledge-dialog-form"
        @submit.prevent="saveKnowledgePoint"
      >
        <header class="ep-card-head">
          <h3 id="kp-title">
            {{ editingPoint ? "编辑知识点" : "新增手动知识点" }}
          </h3>
          <button
            type="button"
            class="kp-dialog-close"
            aria-label="关闭窗口"
            :disabled="opBusy"
            @click="toggleEditor()"
          >
            <Close class="ep-icon" aria-hidden="true" />
          </button>
        </header>
        <p v-if="editorError" role="alert" class="ep-error">
          {{ editorError }}
        </p>
        <div v-if="editConflict" class="ep-fields">
          最新内容 · {{ editConflict.chapter }} / {{ editConflict.title }}
          <KnowledgeText :text="editConflict.description" />
          <button
            type="button"
            @click="
              editingPoint = editConflict;
              if (!sourcesChanged) draftSources = [...editConflict.sources];
              editConflict = undefined;
              editorError = '';
            "
          >
            保留我的输入，核对后重新保存
          </button>
          <button type="button" @click="startKnowledgeEdit(editConflict)">
            载入最新内容
          </button>
        </div>
        <label
          >知识点标题<input v-model="newKpTitle" maxlength="120" required
        /></label>
        <label>章节<input v-model="newKpChapter" maxlength="120" /></label>
        <label
          >说明（支持 Markdown 和 LaTeX）<textarea
            v-model="newKpDesc"
            rows="2"
            maxlength="2000"
          />
        </label>
        <div v-if="newKpDesc.trim()" class="kp-preview">
          <small class="ep-muted">说明预览</small
          ><KnowledgeText :text="newKpDesc" />
        </div>
        <small v-if="sourcesChanged && draftSources.some((s) => !s.valid)"
          >来源变更后，保存时会一并移除失效引用。</small
        >
        <div class="kp-footer">
          <div class="kp-citations">
            <span
              v-for="source in draftSources"
              :key="source.chunkId"
              class="kp-citation"
            >
              <span class="source-pill" :title="source.fileName"
                >{{ sourceLabel(source)
                }}{{ source.valid ? "" : " · 已失效" }}</span
              >
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="opBusy"
                @click="removeDraftSource(source.chunkId)"
              >
                移出引用
              </button>
            </span>
          </div>
          <div class="kp-buttons">
            <button
              type="submit"
              class="primary"
              :disabled="opBusy || !!editConflict || !newKpTitle.trim()"
            >
              {{ opBusy ? "保存中…" : "保存" }}
            </button>
            <button type="button" :disabled="opBusy" @click="toggleEditor">
              取消
            </button>
          </div>
        </div>
      </form>
      <div ref="knowledgeSearchTarget"></div>
    </dialog>
    <Teleport
      v-if="knowledgeSearchTarget"
      :to="knowledgeSearchTarget"
      :disabled="!knowledgeFormOpen"
    >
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
                    course: selected?.id,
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
      </article></Teleport
    >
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
  grid-template-columns: minmax(0, 1fr);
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
.kp-row-content {
  min-width: 0;
  display: grid;
  gap: 5px;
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
.kp-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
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
  line-height: 1.55;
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
  max-width: 100%;
  min-width: 0;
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
  flex: none;
}
.kp-source-chip.is-invalid {
  color: var(--muted);
  cursor: default;
}
.materials-knowledge-row p {
  margin: 0;
  line-height: 1.65;
}
.kp-footer,
.kp-citations,
.kp-citation,
.kp-buttons,
.materials-source-links {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.kp-footer {
  justify-content: space-between;
  gap: 16px;
  margin-top: 6px;
}
.kp-citations,
.materials-source-links {
  flex-wrap: wrap;
}
.kp-buttons {
  flex: none;
}
.kp-citation {
  gap: 14px;
}
.kp-citation button {
  flex: none;
}
.materials-source-links {
  margin-left: auto;
  justify-content: flex-end;
}
.source-pill {
  max-width: 100%;
  min-width: 0;
  padding: 4px 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 8%, var(--surface));
  border: 1px solid color-mix(in srgb, var(--accent) 18%, transparent);
  border-radius: 6px;
  font-size: var(--text-caption);
  font-weight: 600;
}
a.source-pill:hover {
  text-decoration: underline;
}
.kp-preview {
  min-width: 0;
  padding: 10px 12px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-control);
}
.kp-sources {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  margin: 10px 0;
}
.kp-sources button {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  min-width: 0;
  max-width: 100%;
  border-radius: 7px;
  font-size: var(--text-caption);
  color: var(--muted);
}
.kp-sources span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 22ch;
}
.kp-sources small {
  font-size: inherit;
  font-variant-numeric: tabular-nums;
  opacity: 0.85;
}
.kp-sources button[aria-pressed="true"] {
  color: var(--accent);
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 8%, var(--surface));
}
.materials-knowledge-row {
  grid-template-columns: minmax(0, 1fr);
}
.kp-legacy {
  margin-top: 14px;
  color: var(--muted);
  font-size: var(--text-ui);
  overflow-wrap: anywhere;
}
.kp-legacy summary {
  cursor: pointer;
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
.materials-editor,
.materials-search {
  margin-top: 20px;
}
.materials-editor {
  scroll-margin-top: 90px;
  padding: 16px;
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding-top: 13px;
  border-top: 1px solid var(--line);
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
}
@media (max-width: 970px), (max-height: 619px) {
  .knowledge-scroll-body,
  .materials-doc-list {
    flex: 0 1 auto;
    max-height: min(60dvh, 32rem);
    overflow-y: auto;
    scrollbar-width: thin;
  }
}

.knowledge-dialog {
  width: min(680px, 94vw);
  max-height: 88dvh;
  overflow: auto;
  margin: auto;
  padding: 20px;
  color: var(--ink);
}
.knowledge-dialog::backdrop {
  background: rgb(15 23 42 / 0.35);
}
.knowledge-dialog-form {
  margin-top: 0;
}
.knowledge-dialog-form h3 {
  margin: 0;
}
.kp-dialog-close {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  min-height: 32px;
  padding: 0;
  border-color: transparent;
  background: transparent;
  color: var(--muted);
  border-radius: var(--radius-control);
}
.kp-dialog-close:hover {
  background: var(--surface-alt);
  color: var(--ink);
}
.kp-sources {
  max-height: 115px;
  overflow: auto;
}
</style>
