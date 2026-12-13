<script setup lang="ts">
import {
  ArrowLeft,
  ArrowRight,
  CircleCheck,
  View,
  Collection,
  Connection,
  DataAnalysis,
  Reading,
  Star,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { mockEnabled } from "../../api";
import { usePdfPage } from "./usePdfPage";
import { findQuoteRange } from "./quoteRange";
import "./pdfPage.css";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import { formatUserError } from "../../workspace/jobPresentation";
import {
  createMaterialNote,
  deleteMaterialNote,
  getMaterialPdfUrl,
  getSource,
  listKnowledge,
  listMaterialNotes,
  listMaterials,
  listPages,
  updateMaterialNote,
} from "../materials/data";
import { useCourses } from "../../workspace/courses";
import {
  activeMode,
  studyModes,
  usePreferences,
} from "../../workspace/preferences";
import { browserState } from "../../workspace/storage";
import {
  recentReading,
  rememberReading,
} from "../../workspace/readingPosition";
import type { components } from "../../types/api.generated";

type Schema = components["schemas"];
const route = useRoute();
const router = useRouter();
const { preferences } = usePreferences();
const {
  courses,
  selected,
  refresh,
  error: coursesError,
  loading: coursesLoading,
} = useCourses();
const materials = ref<Schema["Material"][]>([]);
const activeMaterial = ref<Schema["Material"] | null>(null);
const pages = ref<Schema["MaterialPage"][]>([]);
const points = ref<Schema["KnowledgePoint"][]>([]);
const remoteNotes = ref<Schema["Note"][]>([]);
const pageNumber = ref(1);
const tab = ref<"points" | "notes">("points");
const pointsScope = ref<"page" | "all">("page");
const summaryVisible = ref(false);
const pdfVisible = ref(false);
const companionVisible = ref(true);
const activeNoteId = ref("");
const activeNoteQuote = ref("");
const highlightMark = ref<HTMLElement | null>(null);
const visited = browserState<Record<string, number[]>>(
  "ep-reader-visits",
  {},
  "sessionStorage",
);
const excerpts = browserState<Record<string, string>>(
  "ep-reader-excerpts",
  {},
  "sessionStorage",
);
const selection = ref("");
const content = ref<HTMLElement | null>(null);
const tabs = {
  points: "关联知识点",
  notes: "我的笔记",
} as const;
const notes = ref<string[]>([]);
const noteComposerOpen = ref(false);
const noteOrigin = ref({ material: "", page: 1 });
const suggestedQuote = computed(
  () =>
    pages.value
      .find((p) => p.page === noteOrigin.value.page)
      ?.text?.trim()
      .split(/[。！？\n]/)[0]
      ?.trim()
      .slice(0, 80) ?? "",
);
const savedNote = ref("");
function canLeaveNotes() {
  if (noteBusy.value) return false;
  const dirty =
    (noteComposerOpen.value &&
      (noteTextDraft.value.trim() || noteQuoteDraft.value)) ||
    (editingNoteId.value &&
      editingNoteText.value !==
        remoteNotes.value.find((n) => n.id === editingNoteId.value)?.text);
  return !dirty || window.confirm("笔记还未保存，确定放弃修改并离开吗？");
}
onBeforeRouteLeave((to) => to.path === "/auth" || canLeaveNotes());
onBeforeRouteUpdate(
  (to, from) =>
    ["course", "material", "page", "chunk"].every(
      (key) => to.query[key] === from.query[key],
    ) || canLeaveNotes(),
);
const noteQuoteDraft = ref("");
const noteTextDraft = ref("");
const editingNoteId = ref("");
const editingNoteText = ref("");
const confirmDeleteNoteId = ref("");
const noteBusy = ref(false);
const noteError = ref("");
const notesReadError = ref("");
const notesLoading = ref(false);
const pointsError = ref("");
const pointsLoading = ref(false);
const pointsReload = ref(0);
let noteReadSequence = 0;
let pendingNoteCreate: { signature: string; key: string } | null = null;

const scale = ref(100);
const loading = ref(false);
const error = ref("");
const sourceNotice = ref("");
const reload = ref(0);
const readerText = ref<HTMLElement | null>(null);
const page = computed(() =>
  pages.value.find((item) => item.page === pageNumber.value),
);
const pageIndex = computed(() =>
  pages.value.findIndex((item) => item.page === pageNumber.value),
);
const materialId = computed(() => activeMaterial.value?.id ?? "");
const viewedPages = computed(
  () =>
    pages.value.filter((item) =>
      visited.value[materialId.value]?.includes(item.page),
    ).length,
);
watch([materialId, pageNumber], ([id, number]) => {
  selection.value = "";
  if (!id || !pages.value.some((item) => item.page === number)) return;
  if (selected.value) rememberReading(selected.value.id, id, number);
  const previous = visited.value[id] ?? [];
  if (!previous.includes(number)) visited.value[id] = [...previous, number];
});
const materialPoints = computed(() =>
  points.value.filter((point) =>
    point.sources.some(
      (source) => source.materialId === materialId.value && source.valid,
    ),
  ),
);
const pagePoints = computed(() =>
  materialPoints.value.filter((point) =>
    point.sources.some(
      (source) =>
        source.materialId === materialId.value &&
        source.page === pageNumber.value &&
        source.valid,
    ),
  ),
);
const pageRemoteNotes = computed(() =>
  remoteNotes.value.filter((item) => item.page === pageNumber.value),
);
const displayedPoints = computed(() =>
  pointsScope.value === "page" ? pagePoints.value : points.value,
);
const noteKey = computed(() => materialId.value + ":" + pageNumber.value);

const pdfHost = ref<HTMLElement | null>(null);
const {
  state: pdfState,
  rendered,
  reloadPdf,
} = usePdfPage(
  pdfHost,
  () =>
    mockEnabled || !materialId.value ? "" : getMaterialPdfUrl(materialId.value),
  pageNumber,
  () => ((scale.value / 100) * preferences.value.fontSize) / 14,
  () =>
    activeNoteQuote.value ||
    pageRemoteNotes.value.find((item) => item.quote)?.quote ||
    "",
);
let locatingNote = false;
function scrollToQuote() {
  if (!locatingNote || !activeNoteQuote.value) return;
  const marker = rendered.value?.querySelector(".pdf-highlight");
  if (
    !rendered.value &&
    pdfState.value !== "image" &&
    pdfState.value !== "failed"
  )
    return;
  locatingNote = false;
  sourceNotice.value = marker
    ? `已跳转到第 ${pageNumber.value} 页并高亮笔记摘录。`
    : `已定位第 ${pageNumber.value} 页，未能在原页中精确定位这段摘录。`;
  marker?.scrollIntoView({ block: "center", inline: "nearest" });
}
watch([rendered, pdfState], () => nextTick(scrollToQuote), { flush: "post" });

const highlight = computed(() => {
  const text = page.value?.text;
  if (!text) return null;
  const excerpt = mockEnabled
    ? excerpts.value[noteKey.value]
    : activeNoteQuote.value ||
      (pageRemoteNotes.value.find((item) => item.quote)?.quote ?? "");
  const range = excerpt ? findQuoteRange(text, excerpt) : null;
  return range
    ? {
        before: text.slice(0, range.start),
        excerpt: text.slice(range.start, range.end),
        after: text.slice(range.end),
      }
    : null;
});
const chapters = computed(() => {
  const groups = new Map<string, Schema["KnowledgePoint"][]>();
  for (const point of materialPoints.value) {
    const chapter = point.chapter || "未分类";
    groups.set(chapter, [...(groups.get(chapter) ?? []), point]);
  }
  return Array.from(groups.entries());
});
function formatError(cause: unknown, fallback: string) {
  return formatUserError(cause, fallback);
}
function captureSelection() {
  const selectedText = window.getSelection();
  const container = mockEnabled ? content.value : pdfHost.value;
  const picked =
    selectedText?.anchorNode &&
    selectedText.focusNode &&
    container?.contains(selectedText.anchorNode) &&
    container?.contains(selectedText.focusNode)
      ? selectedText.toString().trim().slice(0, 320)
      : "";
  if (mockEnabled || !picked) {
    selection.value = picked;
    return;
  }
  const original = page.value?.text ?? "";
  const match = findQuoteRange(original, picked);
  selection.value = match
    ? original.slice(match.start, match.end).trim().slice(0, 400)
    : "";
  if (!match)
    sourceNotice.value =
      "这段文字与资料索引不一致，请缩短选区，或在笔记中核对可用摘录。";
}
function validSourcesOf(point: Schema["KnowledgePoint"]) {
  return point.sources.filter((item) => item.valid);
}
function openPointSource(
  point: Schema["KnowledgePoint"],
  preferred?: Schema["SourceRef"],
) {
  const source =
    (preferred?.valid ? preferred : undefined) ??
    point.sources.find(
      (item) => item.valid && item.materialId === materialId.value,
    ) ??
    point.sources.find((item) => item.valid);
  if (!source) {
    sourceNotice.value = "该知识点没有可用的资料来源，暂时无法定位原文。";
    return;
  }
  activeNoteId.value = "";
  activeNoteQuote.value = "";
  pdfVisible.value = false;
  summaryVisible.value = false;
  tab.value = "points";
  sourceNotice.value = `已定位到「${point.title}」来源页（${source.fileName} · 第 ${source.page} 页）。`;
  if (source.materialId === materialId.value) {
    pageNumber.value = source.page;
    readerText.value?.scrollTo({ top: 0 });
    return;
  }
  void router.push({
    path: "/learning",
    query: {
      material: source.materialId,
      page: String(source.page),
      ...(mockEnabled ? {} : { chunk: source.chunkId }),
    },
  });
}
function openPoint(point: Schema["KnowledgePoint"]) {
  openPointSource(point);
}
async function openNote(
  target: number | Pick<Schema["Note"], "id" | "page" | "quote">,
) {
  const targetPage = typeof target === "number" ? target : target.page;
  const quote =
    typeof target === "number"
      ? (excerpts.value[materialId.value + ":" + target] ?? "")
      : (target.quote ?? "");
  activeNoteId.value = typeof target === "number" ? "" : target.id;
  activeNoteQuote.value = quote;
  pdfVisible.value = false;
  summaryVisible.value = false;
  tab.value = "notes";
  if (pages.value.some((item) => item.page === targetPage)) {
    pageNumber.value = targetPage;
  }
  await nextTick();
  const currentText = page.value?.text ?? "";
  if (!quote.trim()) {
    sourceNotice.value = `已跳转到第 ${targetPage} 页（该笔记未附带原文摘录）。`;
    readerText.value?.scrollTo({ top: 0 });
    return;
  }
  if (!mockEnabled) {
    locatingNote = true;
    scrollToQuote();
  } else if (findQuoteRange(currentText, quote)) {
    sourceNotice.value = `已跳转到第 ${targetPage} 页并高亮笔记摘录。`;
    highlightMark.value?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
  } else {
    sourceNotice.value = `已跳转到第 ${targetPage} 页，但未能在本页正文中匹配到该笔记的摘录文字。`;
    readerText.value?.scrollTo({ top: 0 });
  }
}
const marked = computed(() =>
  mockEnabled
    ? notes.value.includes(noteKey.value)
    : pageRemoteNotes.value.length > 0,
);
const markedPages = computed(() =>
  mockEnabled
    ? pages.value.filter((item) =>
        notes.value.includes(materialId.value + ":" + item.page),
      )
    : pages.value.filter((item) =>
        remoteNotes.value.some((note) => note.page === item.page),
      ),
);
const noteCount = computed(() =>
  mockEnabled ? markedPages.value.length : remoteNotes.value.length,
);
const readerFontSize = computed(
  () => `${Math.round((preferences.value.fontSize * scale.value) / 100)}px`,
);

function changeCourse(id: string) {
  if (id !== selected.value?.id)
    void router.replace({ path: "/learning", query: { course: id } });
}
function changeMaterial(id: string) {
  void router.replace({
    path: "/learning",
    query: { course: selected.value?.id, material: id },
  });
}
function turnPage(number?: number) {
  if (
    number === undefined ||
    number === pageNumber.value ||
    !pages.value.some((item) => item.page === number)
  )
    return;
  activeNoteId.value = "";
  activeNoteQuote.value = "";
  pageNumber.value = number;
  readerText.value?.scrollTo({ top: 0 });
}
function retry() {
  if (!canLeaveNotes()) return;
  void refresh();
  reload.value++;
}
function handleReaderKeydown(event: KeyboardEvent) {
  if (
    event.target !== event.currentTarget ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    summaryVisible.value ||
    !pages.value.length
  )
    return;
  if (event.key === "ArrowLeft" && pageIndex.value > 0) {
    event.preventDefault();
    turnPage(pages.value[pageIndex.value - 1]?.page);
  } else if (
    event.key === "ArrowRight" &&
    pageIndex.value < pages.value.length - 1
  ) {
    event.preventDefault();
    turnPage(pages.value[pageIndex.value + 1]?.page);
  }
}
onMounted(() => {
  void refresh();
  try {
    const stored: unknown = JSON.parse(
      sessionStorage.getItem("ep-study-marks") ?? "[]",
    );
    if (Array.isArray(stored))
      notes.value = stored.filter(
        (note): note is string => typeof note === "string",
      );
  } catch {
    /* use empty marks */
  }
});
watch(
  [activeMode, () => route.query.mode],
  ([mode, entryMode], previous) => {
    const selectedMode =
      previous?.[0] && mode !== previous[0] ? mode : (entryMode ?? mode);
    tab.value = selectedMode === "fragment" ? "notes" : "points";
    summaryVisible.value = false;
  },
  { immediate: true },
);
watch(
  [
    () => selected.value?.id,
    () => route.query.material,
    () => route.query.page,
    () => route.query.chunk,
    reload,
  ],
  async (
    [id, requestedMaterial, requestedPage, requestedChunk],
    _,
    onCleanup,
  ) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    loading.value = Boolean(id);
    pages.value = [];
    points.value = [];
    remoteNotes.value = [];
    materials.value = [];
    activeMaterial.value = null;
    pdfVisible.value = false;
    summaryVisible.value = false;
    error.value = "";
    sourceNotice.value = "";
    noteError.value = "";
    noteComposerOpen.value = false;
    savedNote.value = "";
    editingNoteId.value = "";
    if (!id) return;
    try {
      let resolvedMaterial =
        typeof requestedMaterial === "string" ? requestedMaterial : "";
      let resolvedPage =
        typeof requestedPage === "string" ? Number(requestedPage) : undefined;
      if (
        !mockEnabled &&
        typeof requestedChunk === "string" &&
        requestedChunk
      ) {
        try {
          const source = await getSource(requestedChunk);
          if (!active) return;
          if (!source.valid) {
            sourceNotice.value = "该引用来源已失效，已切换至当前课程可用资料。";
          } else {
            resolvedMaterial = source.materialId;
            resolvedPage = source.page;
          }
        } catch {
          if (!active) return;
          sourceNotice.value = "该引用来源不可访问，已切换至当前课程可用资料。";
        }
      }
      const ready = (await listMaterials(id)).filter(
        (item) => item.status === "ready",
      );
      if (!active) return;
      materials.value = ready;
      const recent =
        !resolvedMaterial && !requestedChunk && !resolvedPage
          ? recentReading(id)
          : undefined;
      const resumed =
        recent && ready.find((item) => item.id === recent.material);
      if (recent && !resumed)
        sourceNotice.value =
          "上次阅读的资料暂不可用。可从资料列表选择其他讲义。";
      if (resumed) resolvedPage = recent?.page;
      const target = resolvedMaterial
        ? ready.find((item) => item.id === resolvedMaterial)
        : resumed || ready[0];
      if (!target) {
        if (resolvedMaterial)
          error.value = "所请求的资料不在当前课程中，或尚不可阅读。";
        return;
      }
      const nextPages = await listPages(target.id, target.pageCount);
      if (!active) return;
      pages.value = nextPages;
      const requested = resolvedPage ?? nextPages[0]?.page;
      pageNumber.value =
        nextPages.find((item) => item.page === requested)?.page ??
        nextPages[0]?.page ??
        1;
      activeMaterial.value = target;
    } catch (cause) {
      if (active)
        error.value = cause instanceof Error ? cause.message : "正文暂不可用。";
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);

watch(
  [materialId, pointsReload],
  async ([material], _, onCleanup) => {
    const id = selected.value?.id;
    pointsError.value = "";
    pointsLoading.value = Boolean(id && material);
    if (!id || !material) return;
    let active = true;
    onCleanup(() => {
      active = false;
    });
    try {
      const loaded = await listKnowledge(id);
      if (active) points.value = loaded;
    } catch (cause) {
      if (active)
        pointsError.value = formatError(cause, "暂时无法读取关联知识点。");
    } finally {
      if (active) pointsLoading.value = false;
    }
  },
  { immediate: true },
);

watch(materialId, (material) => {
  noteReadSequence++;
  notesReadError.value = "";
  notesLoading.value = false;
  if (material) void reloadRemoteNotes();
});

async function reloadRemoteNotes() {
  if (mockEnabled || !materialId.value) return;
  const material = materialId.value;
  const request = ++noteReadSequence;
  notesLoading.value = true;
  notesReadError.value = "";
  try {
    const res = await listMaterialNotes(material);
    if (request === noteReadSequence && material === materialId.value)
      remoteNotes.value = res.items;
  } catch (cause) {
    if (request === noteReadSequence && material === materialId.value)
      notesReadError.value = formatError(cause, "暂时无法读取笔记。");
  } finally {
    if (request === noteReadSequence) notesLoading.value = false;
  }
}

function openNoteComposer() {
  if (noteBusy.value) return;
  noteError.value = "";
  savedNote.value = "";
  companionVisible.value = true;
  tab.value = "notes";
  if (noteComposerOpen.value && noteOrigin.value.page === pageNumber.value) {
    if (selection.value) {
      noteQuoteDraft.value = selection.value;
      selection.value = "";
      window.getSelection()?.removeAllRanges();
    }
    return;
  }
  if (noteComposerOpen.value && !canLeaveNotes()) return;
  noteOrigin.value = { material: materialId.value, page: pageNumber.value };
  noteComposerOpen.value = true;
  noteQuoteDraft.value = selection.value;
  noteTextDraft.value = "";
  if (selection.value) {
    selection.value = "";
    window.getSelection()?.removeAllRanges();
  }
}

async function submitRemoteNote() {
  if (mockEnabled || !materialId.value || noteBusy.value) return;
  const text = noteTextDraft.value.trim();
  const quote = noteQuoteDraft.value.trim();
  const origin = noteOrigin.value;
  if (!text || !quote || origin.material !== materialId.value) return;
  noteBusy.value = true;
  noteError.value = "";
  const signature = JSON.stringify([origin.material, origin.page, quote, text]);
  if (pendingNoteCreate?.signature !== signature) {
    pendingNoteCreate = { signature, key: crypto.randomUUID() };
  }
  try {
    const created = await createMaterialNote(origin.material, {
      page: origin.page,
      quote,
      text,
      idempotencyKey: pendingNoteCreate.key,
    });
    if (origin.material !== materialId.value) return;
    remoteNotes.value = [created, ...remoteNotes.value];
    savedNote.value = "笔记已保存到第 " + origin.page + " 页。";
    noteComposerOpen.value = false;
    noteQuoteDraft.value = "";
    noteTextDraft.value = "";
    pendingNoteCreate = null;
  } catch (cause) {
    noteError.value = formatError(cause, "保存笔记失败。");
  } finally {
    noteBusy.value = false;
  }
}

function startEditNote(note: Schema["Note"]) {
  editingNoteId.value = note.id;
  editingNoteText.value = note.text;
  noteError.value = "";
}

async function saveEditNote(note: Schema["Note"]) {
  if (mockEnabled || noteBusy.value || !editingNoteText.value.trim()) return;
  noteBusy.value = true;
  noteError.value = "";
  try {
    const updated = await updateMaterialNote(note.id, {
      revision: note.revision,
      text: editingNoteText.value.trim(),
    });
    remoteNotes.value = remoteNotes.value.map((item) =>
      item.id === updated.id ? updated : item,
    );
    editingNoteId.value = "";
    editingNoteText.value = "";
  } catch (cause) {
    noteError.value = formatError(cause, "更新笔记失败。");
    if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
      editingNoteId.value = "";
      await reloadRemoteNotes();
    }
  } finally {
    noteBusy.value = false;
  }
}

async function removeRemoteNote(note: Schema["Note"]) {
  if (mockEnabled || noteBusy.value) return;
  noteBusy.value = true;
  noteError.value = "";
  try {
    await deleteMaterialNote(note.id, note.revision);
    remoteNotes.value = remoteNotes.value.filter((item) => item.id !== note.id);
    if (editingNoteId.value === note.id) editingNoteId.value = "";
    confirmDeleteNoteId.value = "";
  } catch (cause) {
    noteError.value = formatError(cause, "删除笔记失败。");
    if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
      await reloadRemoteNotes();
    }
  } finally {
    noteBusy.value = false;
  }
}

function toggleMark() {
  if (!mockEnabled) {
    openNoteComposer();
    return;
  }
  const id = noteKey.value;
  if (selection.value && page.value?.text?.includes(selection.value)) {
    excerpts.value[id] = selection.value;
    if (!marked.value) notes.value = [...notes.value, id];
    selection.value = "";
    window.getSelection()?.removeAllRanges();
  } else if (marked.value) {
    notes.value = notes.value.filter((note) => note !== id);
    delete excerpts.value[id];
  } else {
    notes.value = [...notes.value, id];
  }
  try {
    sessionStorage.setItem("ep-study-marks", JSON.stringify(notes.value));
  } catch {
    /* in-memory state remains available */
  }
}
const courseOptions = computed(() =>
  courses.value.map((course) => ({ value: course.id, label: course.name })),
);
const materialOptions = computed(() =>
  materials.value.map((item) => ({ value: item.id, label: item.fileName })),
);
const pageOptions = computed(() =>
  pages.value.map((item) => ({
    value: item.page,
    label: `第 ${item.page} 页`,
  })),
);
</script>

<template>
  <section aria-labelledby="reader-title">
    <header class="ep-page-head">
      <div>
        <h1 id="reader-title">
          {{
            summaryVisible && activeMaterial
              ? activeMaterial.fileName.replace(/\.pdf$/i, "") + " · 学习总结"
              : "在线学习"
          }}
        </h1>
      </div>
      <button
        v-if="summaryVisible"
        type="button"
        @click="summaryVisible = false"
      >
        <ArrowLeft class="ep-icon" aria-hidden="true" />返回阅读
      </button>
      <div v-else class="reader-controls">
        <label v-if="courses.length" class="ep-course-select"
          >课程
          <AppSelect
            :model-value="selected?.id ?? ''"
            :options="courseOptions"
            aria-label="课程"
            @change="changeCourse(String($event))"
          />
        </label>
        <label
          v-if="materials.length"
          class="ep-course-select reader-material-select"
          :title="activeMaterial?.fileName"
          >资料
          <AppSelect
            :model-value="materialId"
            :options="materialOptions"
            placeholder="选择资料"
            aria-label="资料"
            @change="changeMaterial(String($event))"
          />
        </label>
      </div>
    </header>
    <p v-if="sourceNotice" class="ep-banner" role="status">
      {{ sourceNotice }}
    </p>
    <p v-if="loading || coursesLoading" class="ep-banner" role="status">
      正在加载正文…
    </p>
    <p v-else-if="error || coursesError" class="ep-error" role="alert">
      {{ error || coursesError }}
      <button type="button" @click="retry">重试</button>
    </p>
    <template v-else-if="summaryVisible && activeMaterial">
      <div class="reader-summary-grid">
        <article class="ep-card summary-map">
          <header>
            <h2>知识结构图</h2>
          </header>
          <p v-if="pointsLoading" role="status">正在读取关联知识点…</p>
          <p v-if="pointsError" class="ep-error" role="alert">
            {{ pointsError }}
            <button type="button" @click="pointsReload++">重试知识点</button>
          </p>
          <p
            v-if="!chapters.length && !pointsLoading && !pointsError"
            class="ep-empty"
          >
            暂无关联知识点。
          </p>
          <template v-if="chapters.length">
            <div class="map-root">
              <Connection class="ep-icon" aria-hidden="true" />{{
                activeMaterial.fileName
              }}
            </div>
            <ul class="ep-list map-branches">
              <li
                v-for="[chapter, group] in chapters"
                :key="chapter"
                class="ep-row-card"
              >
                <h3>{{ chapter }}</h3>
                <button
                  v-for="point in group"
                  :key="point.id"
                  :disabled="!point.sources.some((source) => source.valid)"
                  type="button"
                  @click="openPoint(point)"
                >
                  {{ point.title }}
                  <small v-if="!point.sources.some((source) => source.valid)">
                    · 暂无有效来源
                  </small>
                </button>
              </li>
            </ul>
          </template>
        </article>
        <article class="ep-card">
          <h2>阅读覆盖</h2>
          <dl class="summary-metrics">
            <div>
              <dt>已浏览页数</dt>
              <dd>{{ viewedPages }} / {{ pages.length }}</dd>
              <progress
                class="ep-meter"
                aria-label="已浏览页数"
                :value="viewedPages"
                :max="pages.length"
              />
            </div>
            <div>
              <dt>已记笔记页数</dt>
              <dd>
                {{
                  notesLoading || notesReadError
                    ? "—"
                    : markedPages.length + " / " + pages.length
                }}
              </dd>
              <progress
                class="ep-meter"
                aria-label="已记笔记页数"
                :value="
                  notesLoading || notesReadError
                    ? undefined
                    : markedPages.length
                "
                :max="pages.length"
              />
            </div>
            <div>
              <dt>关联知识点</dt>
              <dd>
                {{
                  pointsLoading || pointsError
                    ? "—"
                    : materialPoints.length + " 项"
                }}
              </dd>
            </div>
          </dl>
        </article>
      </div>
      <article class="ep-card summary-notes">
        <h2>我的笔记回顾</h2>
        <template v-if="mockEnabled">
          <p v-if="!markedPages.length" class="ep-empty">暂无重点标注。</p>
          <ul v-else class="ep-grid ep-list">
            <li
              v-for="item in markedPages"
              :key="item.page"
              class="ep-row-card"
            >
              <button type="button" @click="openNote(item.page)">
                第 {{ item.page }} 页
              </button>
              <p class="reader-note-text">
                {{ excerpts[materialId + ":" + item.page] || item.text }}
              </p>
            </li>
          </ul>
        </template>
        <template v-else>
          <p v-if="notesLoading" role="status">正在读取笔记…</p>
          <p v-if="notesReadError" class="ep-error" role="alert">
            {{ notesReadError }}
            <button type="button" @click="reloadRemoteNotes">重试笔记</button>
          </p>
          <p
            v-if="!remoteNotes.length && !notesLoading && !notesReadError"
            class="ep-empty"
          >
            暂无笔记。
          </p>
          <ul v-if="remoteNotes.length" class="ep-grid ep-list">
            <li
              v-for="note in remoteNotes"
              :key="note.id"
              class="ep-row-card ep-fields"
            >
              <button type="button" @click="openNote(note)">
                第 {{ note.page }} 页
              </button>
              <blockquote v-if="note.quote" class="reader-note-quote">
                {{ note.quote }}
              </blockquote>
              <p class="reader-note-text">{{ note.text }}</p>
            </li>
          </ul>
        </template>
      </article>
    </template>
    <template v-else-if="page && activeMaterial">
      <div class="ep-card reader-context">
        <div class="ep-row">
          <span class="reader-mode-dot" :data-mode="activeMode"></span
          ><strong>{{ studyModes[activeMode].label }}</strong>
        </div>
        <div class="reader-progress">
          <span>{{ pageIndex + 1 }} / {{ pages.length }}</span
          ><progress
            class="ep-meter"
            aria-label="阅读位置"
            :value="pageIndex + 1"
            :max="pages.length"
          />
        </div>
        <button
          type="button"
          :aria-expanded="companionVisible"
          aria-controls="reader-companion"
          @click="companionVisible = !companionVisible"
        >
          {{ companionVisible ? "收起侧栏" : "展开侧栏" }}
        </button>
      </div>
      <div
        class="reader-grid"
        :class="{ 'reader-expanded': !companionVisible }"
      >
        <nav class="ep-card reader-outline" aria-label="资料页码">
          <header class="ep-row">
            <Collection class="ep-icon" aria-hidden="true" />
            <div>
              <h2>目录</h2>
              <small>已浏览 {{ viewedPages }} / {{ pages.length }} 页</small>
            </div>
          </header>
          <ol class="ep-list">
            <li v-for="item in pages" :key="item.page">
              <button
                type="button"
                :aria-current="item.page === pageNumber ? 'page' : undefined"
                @click="turnPage(item.page)"
              >
                <span
                  ><strong>第 {{ item.page }} 页</strong></span
                >
                <Star
                  v-if="markedPages.includes(item)"
                  class="ep-icon"
                  aria-label="已有笔记"
                />
                <View
                  v-else-if="visited[materialId]?.includes(item.page)"
                  class="ep-icon read-icon"
                  aria-label="已浏览"
                />
              </button>
            </li>
          </ol>
        </nav>
        <article class="ep-card reader-pane">
          <div class="ep-card-head reader-toolbar">
            <span class="ep-row"
              ><Reading class="ep-icon" aria-hidden="true" /><strong>{{
                "正文 · 第 " + pageNumber + " 页"
              }}</strong></span
            >
            <div class="ep-actions" role="group" aria-label="正文字号">
              <button
                type="button"
                aria-label="减小字号"
                :disabled="scale <= 90"
                @click="scale -= 10"
              >
                A−</button
              ><span class="ep-muted">{{ scale }}%</span
              ><button
                type="button"
                aria-label="增大字号"
                :disabled="scale >= 140"
                @click="scale += 10"
              >
                A+
              </button>
              <button
                v-if="!mockEnabled && !pdfVisible"
                type="button"
                class="tone-indigo"
                @click="pdfVisible = true"
              >
                预览原 PDF
              </button>
              <button
                v-else-if="pdfVisible"
                type="button"
                @click="pdfVisible = false"
              >
                返回阅读
              </button>
              <a
                v-if="!mockEnabled"
                class="ep-button ep-btn-sm tone-indigo"
                :href="getMaterialPdfUrl(materialId)"
                target="_blank"
                rel="noopener"
                >新标签页打开 PDF</a
              >
            </div>
          </div>
          <iframe
            v-if="pdfVisible"
            class="reader-pdf"
            :src="getMaterialPdfUrl(materialId) + '#page=' + pageNumber"
            title="原 PDF 预览"
          />
          <div
            v-else
            ref="readerText"
            class="reader-paper"
            tabindex="0"
            aria-label="当前页正文，使用左右方向键翻页"
            @keydown="handleReaderKeydown"
          >
            <div
              class="reader-sheet"
              :class="{ 'reader-original': !mockEnabled }"
            >
              <div class="ep-card-head reader-sheet-meta">
                <span>{{ selected?.name }}</span
                ><span>P.{{ page.page }} / {{ pages.length }}</span>
              </div>
              <p class="ep-muted reader-shortcut">正文获焦时可按 ← / → 翻页</p>
              <div class="ep-card-head reader-sheet-head">
                <h2>
                  {{ pagePoints[0]?.title ?? "第 " + page.page + " 页" }}
                </h2>
                <button
                  type="button"
                  class="tone-amber"
                  :aria-pressed="mockEnabled ? marked && !selection : false"
                  @mousedown.prevent
                  @click="toggleMark"
                >
                  <Star class="ep-icon" aria-hidden="true" />{{
                    !mockEnabled
                      ? selection
                        ? "摘录并记笔记"
                        : "记笔记"
                      : selection
                        ? "标注选中文本"
                        : marked
                          ? "已标注"
                          : "标注重点"
                  }}
                </button>
              </div>
              <div v-if="!mockEnabled" class="pdf-stage">
                <p v-if="pdfState === 'loading'" role="status" class="ep-muted">
                  正在载入 PDF 原页…
                </p>
                <p v-if="pdfState === 'failed'" role="alert" class="ep-error">
                  原页载入失败，请重试或使用上方的 PDF 预览。
                  <button type="button" @click="reloadPdf">重新载入</button>
                </p>
                <div
                  ref="pdfHost"
                  class="pdf-host"
                  :aria-busy="pdfState === 'loading'"
                  @pointerup="captureSelection"
                  @keyup="captureSelection"
                ></div>
                <p v-if="pdfState === 'image'" class="ep-muted">
                  此页没有可选文字。可点击「记笔记」，核对可用摘录后再保存。
                </p>
              </div>
              <div
                v-else
                ref="content"
                class="reader-text"
                :style="{ fontSize: readerFontSize }"
                @pointerup="captureSelection"
                @keyup="captureSelection"
              >
                <template v-if="highlight"
                  >{{ highlight.before
                  }}<mark ref="highlightMark">{{ highlight.excerpt }}</mark
                  >{{ highlight.after }}</template
                ><template v-else>{{
                  page.text || "本页暂无可提取文本。"
                }}</template>
              </div>
              <div v-if="pageIndex === pages.length - 1" class="reader-finish">
                <CircleCheck class="ep-icon" aria-hidden="true" />
                <strong>已到末页</strong>
                <button
                  class="primary"
                  type="button"
                  @click="summaryVisible = true"
                >
                  学习总结
                </button>
              </div>
            </div>
          </div>
          <div class="ep-card-head reader-pagination">
            <button
              type="button"
              :disabled="pageIndex <= 0"
              @click="turnPage(pages[pageIndex - 1]?.page)"
            >
              <ArrowLeft class="ep-icon" aria-hidden="true" />上一页
            </button>
            <label class="reader-page-jump"
              >跳至
              <AppSelect
                class="reader-page-select"
                :model-value="pageNumber"
                :options="pageOptions"
                aria-label="跳转页码"
                @change="turnPage(Number($event))"
              />
            </label>
            <button
              type="button"
              :disabled="pageIndex >= pages.length - 1"
              @click="turnPage(pages[pageIndex + 1]?.page)"
            >
              下一页<ArrowRight class="ep-icon" aria-hidden="true" />
            </button>
          </div>
        </article>
        <aside
          v-show="companionVisible"
          id="reader-companion"
          class="ep-card reader-companion"
        >
          <div class="ep-tabs" role="group" aria-label="阅读助手视图">
            <button
              v-for="(label, id) in tabs"
              :key="id"
              type="button"
              :aria-pressed="tab === id"
              @click="tab = id"
            >
              <component
                :is="id === 'points' ? Collection : Star"
                class="ep-icon"
                aria-hidden="true"
              />{{ label
              }}<span class="ep-badge">{{
                id === "points" ? pagePoints.length : noteCount
              }}</span>
            </button>
          </div>
          <template v-if="tab === 'points'">
            <div
              v-if="points.length"
              class="ep-tabs reader-points-scope"
              role="group"
              aria-label="筛选知识点范围"
            >
              <button
                type="button"
                :aria-pressed="pointsScope === 'page'"
                @click="pointsScope = 'page'"
              >
                本页 {{ pagePoints.length }}
              </button>
              <button
                type="button"
                :aria-pressed="pointsScope === 'all'"
                @click="pointsScope = 'all'"
              >
                本课程 {{ points.length }}
              </button>
            </div>
            <p v-if="pointsLoading" role="status">正在读取关联知识点…</p>
            <p v-if="pointsError" class="ep-error" role="alert">
              {{ pointsError }}
              <button type="button" @click="pointsReload++">重试知识点</button>
            </p>
            <p
              v-if="!displayedPoints.length && !pointsError && !pointsLoading"
              class="ep-empty"
            >
              {{
                pointsScope === "page"
                  ? "本页暂无关联知识点。"
                  : "当前课程暂无知识点。"
              }}
            </p>
            <ul v-else class="ep-list">
              <li
                v-for="point in displayedPoints"
                :key="point.id"
                class="ep-row-card reader-point-card"
              >
                <div class="ep-card-head">
                  <div class="eyebrow">{{ point.chapter || "未分类" }}</div>
                  <span
                    class="ep-badge"
                    :data-state="point.included ? 'ready' : undefined"
                    >{{ point.included ? "纳入复习" : "未纳入" }}</span
                  >
                </div>
                <h3>{{ point.title }}</h3>
                <p v-if="point.description">{{ point.description }}</p>
                <div
                  v-if="validSourcesOf(point).length"
                  class="ep-actions reader-point-sources"
                >
                  <button
                    v-for="source in validSourcesOf(point)"
                    :key="source.chunkId"
                    type="button"
                    class="ep-btn-sm tone-teal"
                    @click="openPointSource(point, source)"
                  >
                    {{
                      source.materialId === materialId
                        ? `定位到第 ${source.page} 页`
                        : `${source.fileName} · P.${source.page}`
                    }}
                  </button>
                </div>
                <span v-else class="ep-badge">
                  {{ point.sources.length ? "来源已失效" : "暂无可用资料来源" }}
                </span>
              </li>
            </ul>
          </template>
          <template v-else>
            <p v-if="notesLoading" role="status">正在读取笔记…</p>
            <p v-if="notesReadError" class="ep-error" role="alert">
              {{ notesReadError }}
              <button type="button" @click="reloadRemoteNotes">重试笔记</button>
            </p>
            <p v-if="noteError" class="ep-error" role="alert">
              {{ noteError }}
            </p>
            <p v-if="savedNote" role="status" class="ep-muted">
              {{ savedNote }}
            </p>
            <div
              v-if="!mockEnabled && !noteComposerOpen"
              class="reader-note-actions"
            >
              <button
                type="button"
                class="primary"
                :disabled="noteBusy"
                @click="openNoteComposer"
              >
                + 记第 {{ pageNumber }} 页笔记
              </button>
            </div>
            <form
              v-if="!mockEnabled && noteComposerOpen"
              class="ep-row-card ep-fields reader-note-form"
              @submit.prevent="submitRemoteNote"
            >
              <strong>笔记来源 · 第 {{ noteOrigin.page }} 页</strong>
              <button
                v-if="pageNumber !== noteOrigin.page"
                type="button"
                @click="turnPage(noteOrigin.page)"
              >
                回到来源页
              </button>
              <template v-if="!noteQuoteDraft">
                <p class="ep-muted">
                  {{
                    !mockEnabled &&
                    pdfState === "image" &&
                    pageNumber === noteOrigin.page
                      ? suggestedQuote
                        ? "请对照原页核对下方索引摘录，确认无误后再选用。"
                        : "此页没有可用摘录，暂时无法保存带原文的笔记。"
                      : "请在来源页选中文字，点击「摘录并记笔记」后再保存。"
                  }}
                </p>
                <button
                  v-if="suggestedQuote"
                  class="note-suggestion"
                  type="button"
                  @click="noteQuoteDraft = suggestedQuote"
                >
                  选用摘录「{{ suggestedQuote }}」
                </button>
              </template>
              <div v-if="noteQuoteDraft" class="reader-quote-preview">
                <blockquote class="reader-note-quote">
                  {{ noteQuoteDraft }}
                </blockquote>
                <button
                  type="button"
                  class="note-op-btn"
                  @click="noteQuoteDraft = ''"
                >
                  清除摘录
                </button>
              </div>
              <label
                >笔记内容<textarea
                  v-model="noteTextDraft"
                  rows="3"
                  maxlength="1000"
                  placeholder="记录自己的理解或疑问"
                  :disabled="noteBusy"
                  required
                />
              </label>
              <div class="ep-actions">
                <button
                  type="submit"
                  class="primary"
                  :disabled="
                    noteBusy || !noteTextDraft.trim() || !noteQuoteDraft.trim()
                  "
                >
                  {{ noteBusy ? "保存中…" : "保存" }}
                </button>
                <button
                  type="button"
                  :disabled="noteBusy"
                  @click="noteComposerOpen = false"
                >
                  取消
                </button>
              </div>
            </form>
            <template v-if="mockEnabled">
              <p v-if="!markedPages.length" class="ep-empty">暂无重点标注。</p>
              <ul v-else class="ep-list">
                <li
                  v-for="item in markedPages"
                  :key="item.page"
                  class="ep-row-card"
                >
                  <button type="button" @click="openNote(item.page)">
                    <Star class="ep-icon" aria-hidden="true" />第
                    {{ item.page }} 页
                  </button>
                  <p v-if="item.text" class="reader-note-text">
                    {{ excerpts[materialId + ":" + item.page] || item.text }}
                  </p>
                </li>
              </ul>
            </template>
            <template v-else>
              <p
                v-if="
                  !remoteNotes.length &&
                  !noteComposerOpen &&
                  !notesLoading &&
                  !notesReadError
                "
                class="ep-empty"
              >
                暂无笔记。
              </p>
              <ul v-else class="ep-list">
                <li
                  v-for="note in remoteNotes"
                  :key="note.id"
                  class="ep-row-card ep-fields"
                  :class="{ 'is-active-note': activeNoteId === note.id }"
                >
                  <div class="ep-card-head">
                    <button
                      type="button"
                      class="ep-btn-sm tone-teal"
                      @click="openNote(note)"
                    >
                      定位第 {{ note.page }} 页
                    </button>
                    <div class="ep-actions note-ops">
                      <template v-if="confirmDeleteNoteId === note.id">
                        <button
                          type="button"
                          class="ep-btn-sm tone-danger"
                          :disabled="noteBusy"
                          @click="removeRemoteNote(note)"
                        >
                          确认删除
                        </button>
                        <button
                          type="button"
                          class="ep-btn-sm"
                          :disabled="noteBusy"
                          @click="confirmDeleteNoteId = ''"
                        >
                          取消
                        </button>
                      </template>
                      <template v-else>
                        <button
                          type="button"
                          class="ep-btn-sm tone-indigo"
                          :disabled="noteBusy"
                          @click="startEditNote(note)"
                        >
                          编辑
                        </button>
                        <button
                          type="button"
                          class="ep-btn-sm tone-danger"
                          :disabled="noteBusy"
                          @click="confirmDeleteNoteId = note.id"
                        >
                          删除
                        </button>
                      </template>
                    </div>
                  </div>
                  <button
                    v-if="note.quote"
                    type="button"
                    class="reader-note-quote reader-note-quote-btn"
                    @click="openNote(note)"
                  >
                    {{ note.quote }}
                  </button>
                  <form
                    v-if="editingNoteId === note.id"
                    class="ep-fields"
                    @submit.prevent="saveEditNote(note)"
                  >
                    <textarea
                      v-model="editingNoteText"
                      rows="3"
                      maxlength="1000"
                      required
                    />
                    <div class="ep-actions">
                      <button
                        type="submit"
                        class="primary"
                        :disabled="noteBusy || !editingNoteText.trim()"
                      >
                        保存
                      </button>
                      <button
                        type="button"
                        :disabled="noteBusy"
                        @click="editingNoteId = ''"
                      >
                        取消
                      </button>
                    </div>
                  </form>
                  <p v-else class="reader-note-text">{{ note.text }}</p>
                </li>
              </ul>
            </template>
          </template>
          <button
            class="tone-indigo reader-summary-link"
            type="button"
            @click="summaryVisible = true"
          >
            <DataAnalysis class="ep-icon" aria-hidden="true" />学习回顾
          </button>
        </aside>
      </div>
    </template>
    <article v-else class="ep-card reader-empty-state">
      <h2>{{ selected ? "暂无可阅读资料" : "请先选择课程" }}</h2>
      <div class="ep-actions">
        <RouterLink
          class="ep-button primary"
          :to="selected ? '/materials' : '/courses'"
          >{{ selected ? "去上传资料" : "前往课程与考试" }}</RouterLink
        >
      </div>
    </article>
  </section>
</template>

<style scoped>
.reader-empty-state {
  display: grid;
  justify-items: start;
  gap: 18px;
}
.reader-empty-state h2,
.reader-empty-state .ep-actions {
  margin: 0;
}
.reader-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-5);
}
.reader-controls label:not(.reader-material-select) {
  width: clamp(195px, 16vw, 240px);
}
.reader-controls .reader-material-select {
  width: clamp(248px, 23vw, 380px);
}
.reader-context {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(190px, 300px) auto;
  align-items: center;
  gap: 15px;
  padding: 8px 13px;
  margin-bottom: 12px;
}
.reader-context small,
.reader-context button,
.reader-progress {
  color: var(--muted);
  font-size: var(--text-caption);
}
.reader-mode-dot {
  width: 8px;
  height: 8px;
  margin-inline: 4px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: var(--focus);
}
.reader-mode-dot[data-mode="fragment"] {
  background: #ac7229;
}
.reader-mode-dot[data-mode="sprint"] {
  background: #b04f50;
}
.reader-progress {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  white-space: nowrap;
}
.reader-grid {
  display: grid;
  grid-template-columns: clamp(132px, 10.5vw, 168px) minmax(0, 1fr) clamp(
      270px,
      22vw,
      320px
    );
  gap: var(--space-3);
  align-items: start;
}
.reader-grid.reader-expanded {
  grid-template-columns: minmax(136px, 210px) minmax(0, 1fr);
}
.reader-grid .ep-card {
  margin: 0;
}
.reader-outline,
.reader-companion {
  position: sticky;
  top: 78px;
  overflow: auto;
  scrollbar-width: thin;
  max-height: calc(100dvh - 94px);
  padding: 0;
}
.reader-outline header {
  padding: 14px 13px;
  flex-wrap: nowrap;
  border-bottom: 1px solid var(--line);
}
.reader-outline header > div {
  min-width: 0;
}
.reader-outline header small {
  display: block;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.reader-outline ol {
  padding: 9px;
  margin: 0;
  gap: var(--space-1);
}
.reader-outline button {
  width: 100%;
  justify-content: space-between;
  text-align: left;
  border-color: transparent;
  min-height: 38px;
}
.reader-outline button[aria-current="page"] {
  color: var(--accent);
  background: var(--soft);
  border-color: var(--soft-line);
}
.read-icon {
  color: var(--muted);
}
.reader-pane {
  overflow: hidden;
  padding: 0;
}
.reader-toolbar,
.reader-pagination {
  padding: 10px 13px;
}
.reader-page-jump {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-ui);
  font-weight: 600;
  color: var(--muted);
}
.reader-page-select {
  width: 124px;
  min-width: 124px;
}
.reader-toolbar {
  background: var(--surface-alt);
}
.reader-toolbar strong {
  overflow-wrap: anywhere;
}
.reader-paper {
  background: var(--surface);
  border-block: 1px solid var(--line-soft);
  padding: 0;
}
.reader-pdf {
  display: block;
  width: 100%;
  min-height: min(65vh, 720px);
  border: 1px solid var(--line);
  background: var(--surface);
}
.reader-shortcut {
  margin-block: 6px;
  font-size: var(--text-caption);
}
.reader-paper:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.reader-toolbar button {
  min-height: var(--control-sm);
  padding: 0 9px;
  font-size: var(--text-caption);
}
.reader-sheet {
  max-width: 760px;
  margin: 0 auto;
  min-height: 540px;
  padding: clamp(18px, 2vw, 30px);
}
.reader-note-form .note-suggestion {
  white-space: normal;
  overflow-wrap: anywhere;
  text-align: left;
  line-height: 1.65;
  padding: 8px 12px;
}
.reader-sheet-meta {
  color: var(--muted);
  font-size: var(--text-caption);
  letter-spacing: 0.04em;
}
.reader-sheet-head {
  margin-block: 18px 12px;
}
.reader-sheet-head h2 {
  font-size: clamp(19px, 1.7vw, 24px);
  letter-spacing: -0.02em;
  overflow-wrap: anywhere;
}
.reader-text {
  margin: 16px 0;
  line-height: 1.9;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.reader-text mark {
  background: color-mix(in srgb, #e5a93d 22%, var(--surface-elevated));
  border-bottom: 2px solid #e5a93d;
  border-radius: 2px;
  padding: 1px 2px;
  color: var(--ink);
}
.reader-finish {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: var(--space-2);
  margin-top: 20px;
  padding-top: 15px;
  border-top: 1px solid var(--line);
}
.reader-companion {
  padding: var(--space-3);
}
.reader-companion .ep-tabs button {
  flex: 1;
  font-size: var(--text-caption);
}
.reader-companion .ep-tabs .ep-badge {
  padding-inline: 5px;
}
.reader-note-actions {
  margin-top: 12px;
}
.reader-note-actions button {
  width: 100%;
}
.reader-note-form {
  margin-top: 10px;
}
.reader-note-quote {
  margin: 0;
  padding: 6px 10px;
  border-inline-start: 2px solid var(--accent);
  background: var(--surface);
  color: var(--muted);
  font-size: var(--text-caption);
  line-height: 1.5;
}
.reader-note-quote-btn {
  display: block;
  width: 100%;
  min-height: 0;
  text-align: left;
  white-space: normal;
  font-weight: 450;
  border-radius: var(--radius-sm);
}
.reader-points-scope {
  margin-top: 10px;
}
.reader-point-card {
  display: grid;
  gap: 6px;
}
.reader-point-sources {
  margin-top: 2px;
}
.is-active-note {
  border-color: var(--teal-line);
  background: color-mix(in srgb, var(--teal) 5%, var(--surface-alt));
}
.reader-quote-preview {
  display: grid;
  gap: var(--space-1);
  justify-items: start;
}
.note-page-btn {
  min-height: 26px;
  padding: 2px 8px;
  font-size: var(--text-caption);
}
.note-ops {
  gap: var(--space-1);
}
.note-op-btn {
  min-height: 26px;
  padding: 2px 7px;
  font-size: var(--text-caption);
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}
.note-op-btn:hover:not(:disabled) {
  background: var(--surface);
  color: var(--ink);
}
.note-op-danger:hover:not(:disabled) {
  color: var(--danger);
  background: var(--danger-soft);
}
.reader-companion .reader-summary-link {
  margin-top: 12px;
  width: 100%;
}
.reader-note-text {
  margin: 0;
  font-size: var(--text-ui);
  line-height: 1.6;
  white-space: pre-wrap;
}
.reader-summary-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(300px, 0.75fr);
  gap: var(--space-4);
  align-items: stretch;
}
.reader-summary-grid .ep-card {
  margin: 0;
}
.map-root {
  width: fit-content;
  min-width: 190px;
  max-width: 100%;
  margin: 24px auto 0;
  padding: 12px 20px;
  border: 1px solid var(--soft-line);
  border-radius: var(--radius-control);
  background: var(--soft);
  color: var(--accent);
  font-weight: 700;
  text-align: center;
  overflow-wrap: anywhere;
}
.map-root svg {
  vertical-align: middle;
  margin-inline-end: 6px;
}
.map-branches {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 165px), 1fr));
  align-items: start;
  padding-top: 28px;
  position: relative;
  margin-top: 0;
}
.map-branches::before {
  content: "";
  position: absolute;
  inset: 0 auto auto 50%;
  height: 14px;
  border-inline-start: 1px solid var(--soft-line);
}
.map-branches::after {
  content: "";
  position: absolute;
  top: 14px;
  left: 12.5%;
  right: 12.5%;
  height: 1px;
  background: var(--line);
}
.map-branches li {
  display: grid;
  gap: var(--space-2);
  background: var(--surface);
}
.map-branches button {
  text-align: left;
  justify-content: start;
  white-space: normal;
}
.summary-metrics > div {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 6px;
  padding-block: 8px;
}
.summary-metrics dt {
  color: var(--muted);
}
.summary-metrics dd {
  margin: 0;
  font-weight: 700;
}
.summary-metrics progress {
  grid-column: 1 / -1;
}
.summary-notes {
  margin-top: 20px;
}
@media (max-width: 1210px) {
  .reader-grid {
    grid-template-columns: 135px minmax(0, 1fr) 260px;
  }
}
@media (min-width: 981px) and (max-width: 1190px) {
  .reader-grid {
    grid-template-columns: minmax(0, 1fr) 258px;
  }
  .reader-grid.reader-expanded {
    grid-template-columns: minmax(0, 1fr);
  }
  .reader-outline {
    grid-column: 1/-1;
    position: static;
    display: flex;
    align-items: center;
  }
  .reader-outline header {
    padding: 8px 14px;
    border: 0;
    border-right: 1px solid var(--line);
    flex: none;
  }
  .reader-outline ol {
    display: flex;
    overflow-x: auto;
    scrollbar-width: thin;
    padding: 8px;
  }
  .reader-outline li {
    flex: none;
  }
}
@media (max-width: 980px) {
  .reader-grid {
    grid-template-columns: 122px minmax(0, 1fr);
  }
  .reader-companion {
    position: static;
    grid-column: 2;
  }
  .reader-summary-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 650px) {
  .reader-context {
    grid-template-columns: 1fr;
  }
  .reader-grid,
  .reader-grid.reader-expanded {
    grid-template-columns: 1fr;
  }
  .reader-outline {
    position: static;
  }
  .reader-companion {
    grid-column: auto;
  }
}
.reader-original {
  max-width: none;
  padding: 0;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
}
.reader-original .reader-sheet-meta,
.reader-original .reader-shortcut {
  padding-inline: 16px;
  margin: 0;
  letter-spacing: normal;
  overflow-wrap: anywhere;
}
.reader-original .reader-sheet-meta {
  padding-top: 12px;
  justify-content: start;
  gap: 14px;
}
.reader-original .reader-shortcut {
  padding-block: 4px 12px;
}
.reader-original .reader-sheet-head {
  grid-column: 2;
  grid-row: 1 / 3;
  margin: 0;
  padding: 8px 14px 8px 0;
  justify-content: flex-end;
}
.reader-original .reader-sheet-head h2 {
  font-size: var(--text-ui);
  max-width: min(15ch, 14vw);
  line-height: 1.5;
}
.reader-original :is(.pdf-stage, .reader-finish) {
  grid-column: 1/-1;
}
.reader-original .pdf-stage {
  min-height: 260px;
}
.reader-original .pdf-stage p {
  margin-block: 10px;
}
.reader-original .pdf-stage:has(.pdf-host:empty) {
  text-align: center;
  padding-top: 60px;
}
@media (max-width: 1250px) {
  .reader-original {
    display: block;
  }
  .reader-original .reader-sheet-head {
    justify-content: space-between;
    padding: 0 16px 12px;
  }
  .reader-original .reader-sheet-head h2 {
    max-width: none;
  }
}
</style>
