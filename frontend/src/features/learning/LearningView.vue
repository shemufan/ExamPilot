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
import KnowledgeText from "../materials/KnowledgeText.vue";
import KnowledgeDelete from "../materials/KnowledgeDelete.vue";
import PdfRegions from "./PdfRegions.vue";
import { useReadingMarks } from "./useReadingMarks";
import type { Region } from "./regions";
import TaskDirectory from "./TaskDirectory.vue";
import { buildTaskScope, activeTopic, studyLocation } from "./taskScope";
import ReadingTask from "./ReadingTask.vue";
import ReadingQuestion from "./ReadingQuestion.vue";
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
  updateKnowledgePoint,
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
  clearNoteDraftActivity,
  getNoteDraftActivity,
  recentReading,
  rememberReading,
  saveNoteDraftActivity,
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
const tab = ref<"points" | "notes" | "qa" | "cards">("points");
const pointsScope = ref<"page" | "all">("page");
const summaryVisible = ref(false);
const pdfVisible = ref(false);
const taskMode = computed(
  () =>
    !mockEnabled &&
    typeof route.query.task === "string" &&
    typeof route.query.plan === "string",
);
const companionVisible = ref(!taskMode.value);
const readingTask = ref<Schema["StudyTask"]>();
const taskOutline = ref(true);
const currentPlanId = computed(() =>
  typeof route.query.plan === "string" ? route.query.plan : "",
);
watch(
  [
    () => route.query.task,
    currentPlanId,
    () => activeMaterial.value?.id,
    () => selected.value?.id,
  ],
  () => {
    readingTask.value = undefined;
  },
);
watch(taskMode, (enabled) => {
  companionVisible.value = !enabled;
  taskOutline.value = true;
});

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
const pickedText = ref("");
const question = ref("");
const clipMessage = ref("");
function clearSelection() {
  selection.value = "";
  pickedText.value = "";
  clipMessage.value = "";
  window.getSelection()?.removeAllRanges();
}
const cardIndex = ref(0),
  flipped = ref(false);
const reviewedCardIds = ref<string[]>([]);
const cards = computed(() =>
  points.value.filter((p) => p.included && p.description.trim()),
);
const card = computed(() => cards.value[cardIndex.value]);
const reviewedCardCount = computed(
  () =>
    cards.value.filter((item) => reviewedCardIds.value.includes(item.id))
      .length,
);
function markCurrentCardReviewed() {
  const id = card.value?.id;
  if (id && !reviewedCardIds.value.includes(id)) {
    reviewedCardIds.value = [...reviewedCardIds.value, id];
  }
}
function toggleCardFlip() {
  flipped.value = !flipped.value;
  if (flipped.value) markCurrentCardReviewed();
}
function moveCard(delta: number) {
  markCurrentCardReviewed();
  cardIndex.value =
    (cardIndex.value + cards.value.length + delta) % cards.value.length;
  flipped.value = false;
}
function askSelection() {
  if (question.value.trim() && !window.confirm("用本次选文替换未发送的问题？"))
    return;
  question.value = "请结合本课程资料解释这段内容：「" + pickedText.value + "」";
  companionVisible.value = true;
  tab.value = "qa";
  clearSelection();
  nextTick(() =>
    document.querySelector<HTMLTextAreaElement>(".reader-qa textarea")?.focus(),
  );
}
async function copySelection() {
  try {
    await navigator.clipboard.writeText(pickedText.value);
    clipMessage.value = "已复制";
  } catch {
    clipMessage.value = "请按 Ctrl+C 复制";
  }
}
watch(
  () => selected.value?.id,
  () => {
    question.value = "";
  },
);
function isCurrentPage(query: typeof route.query) {
  return (
    !!materialId.value &&
    query.course === selected.value?.id &&
    query.material === materialId.value &&
    query.page === String(pageNumber.value) &&
    !query.chunk
  );
}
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
      (draftAreas.value.length ||
        noteTextDraft.value.trim() ||
        noteQuoteDraft.value)) ||
    (editingNoteId.value &&
      (JSON.stringify(draftAreas.value) !==
        JSON.stringify(regionsFor(editingNoteId.value)) ||
        editingNoteText.value !==
          noteList.value.find((n) => n.id === editingNoteId.value)?.text));
  return !dirty || window.confirm("笔记还未保存，确定放弃修改并离开吗？");
}
onBeforeRouteLeave(
  (to) =>
    (to.path === "/auth" && to.query.expired === "1") ||
    (leavePoint() &&
      canLeaveNotes() &&
      (!question.value.trim() ||
        window.confirm("问题还没发送，确定放弃并离开吗？"))),
);
onBeforeRouteUpdate(
  (to, from) =>
    isCurrentPage(to.query) ||
    ((to.query.course === from.query.course || leavePoint()) &&
      (!question.value.trim() ||
        !to.query.course ||
        to.query.course === selected.value?.id ||
        window.confirm("当前问题尚未发送，确定切换课程吗？")) &&
      (["course", "material", "page", "chunk"].every(
        (key) => to.query[key] === from.query[key],
      ) ||
        canLeaveNotes())),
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
const {
  scale,
  regionsFor: legacyRegions,
  saveRegions,
  localNotes,
  warning,
} = useReadingMarks(materialId);
const noteList = computed(() => [...localNotes.value, ...remoteNotes.value]);
function regionsFor(id: string) {
  return (
    remoteNotes.value.find((n) => n.id === id)?.regions ?? legacyRegions(id)
  );
}
const draftAreas = ref<Region[]>([]);
const draw = ref(false);
const drawing = computed(() =>
  !mockEnabled &&
  companionVisible.value &&
  draw.value &&
  !noteBusy.value &&
  tab.value === "notes" &&
  (noteComposerOpen.value || editingNoteId.value)
    ? "notes"
    : "",
);
const marks = computed(() => {
  const entries = noteList.value
    .filter((n) => n.id !== editingNoteId.value)
    .map((n) => ({ id: n.id, areas: regionsFor(n.id) }));
  if (noteComposerOpen.value || editingNoteId.value)
    entries.push({ id: "draft", areas: draftAreas.value });
  return entries
    .flatMap(({ id, areas }) =>
      areas.map((region, i) => ({ id, region, first: i === 0 })),
    )
    .filter((m) => m.region.page === pageNumber.value);
});
function setMode(mode: typeof tab.value) {
  tab.value = mode;
  draw.value =
    mode === "notes" && !!(noteComposerOpen.value || editingNoteId.value);
  if (mode === "qa" && pickedText.value) askSelection();
  else if (mode === "qa") clearSelection();
}
function pickArea(box: Region, text: string) {
  if (drawing.value !== "notes") return;
  if (!draftAreas.value.length && noteComposerOpen.value)
    noteOrigin.value = { material: materialId.value, page: box.page };
  if (draftAreas.value.length >= 100) {
    noteError.value = "每条笔记最多标注 100 处。";
    return;
  }
  draftAreas.value.push(box);
  if (noteComposerOpen.value && draftAreas.value.length === 1) {
    const original = page.value?.text ?? "";
    const match = findQuoteRange(original, text.slice(0, 390));
    noteQuoteDraft.value = match
      ? original.slice(match.start, match.end).trim().slice(0, 500)
      : "";
  }
}
function undoArea() {
  draftAreas.value.pop();
  if (!draftAreas.value.length && noteComposerOpen.value)
    noteQuoteDraft.value = "";
}
function stopDrawing() {
  draw.value = false;
  draftAreas.value = [];
  if (noteComposerOpen.value && materialId.value) {
    clearNoteDraftActivity(materialId.value);
  }
  noteComposerOpen.value = false;
  editingNoteId.value = "";
}
watch([noteComposerOpen, noteTextDraft, noteQuoteDraft], () => {
  if (mockEnabled || !selected.value || !activeMaterial.value) return;
  if (
    noteComposerOpen.value &&
    (noteTextDraft.value.trim() || noteQuoteDraft.value.trim())
  ) {
    saveNoteDraftActivity({
      courseId: selected.value.id,
      materialId: activeMaterial.value.id,
      fileName: activeMaterial.value.fileName,
      page: noteOrigin.value.page || pageNumber.value,
      quote: noteQuoteDraft.value,
      text: noteTextDraft.value,
    });
  } else if (!noteComposerOpen.value && activeMaterial.value) {
    clearNoteDraftActivity(activeMaterial.value.id);
  }
});
function newNote() {
  if (editingNoteId.value || noteBusy.value) return;
  openNoteComposer();
  draw.value = true;
}
function isLocal(note: Schema["Note"]) {
  return localNotes.value.some((n) => n.id === note.id);
}
watch(materialId, () => {
  draftAreas.value = [];
  draw.value = false;
  activeNoteId.value = "";
  activeNoteQuote.value = "";
});
function notePage(note: Pick<Schema["Note"], "id" | "page">) {
  return regionsFor(note.id)[0]?.page ?? note.page;
}
type Point = Schema["KnowledgePoint"];
const edit = ref<{ point: Point; title: string; description: string }>();
const editError = ref("");
const savingPoint = ref(false);
const pointNotice = ref("");
function leavePoint() {
  const d = edit.value;
  return (
    !savingPoint.value &&
    (!d ||
      (d.title === d.point.title && d.description === d.point.description) ||
      window.confirm("放弃未保存的知识点修改？"))
  );
}
function editPoint(point: Point) {
  if (!leavePoint()) return;
  edit.value = { point, title: point.title, description: point.description };
  editError.value = "";
  pointNotice.value = "";
  void nextTick(() =>
    document.querySelector<HTMLInputElement>(".point-edit input")?.focus(),
  );
}
function pointDeleted(p: Point) {
  if (p.courseId !== selected.value?.id) return;
  points.value = points.value.filter((item) => item.id !== p.id);
  cardIndex.value = 0;
  flipped.value = false;
  pointNotice.value = "已删除「" + p.title + "」。";
}
async function savePoint() {
  const draft = edit.value;
  if (!draft || savingPoint.value || !draft.title.trim()) return;
  savingPoint.value = true;
  editError.value = "";
  try {
    const result = await updateKnowledgePoint(draft.point.id, {
      revision: draft.point.revision,
      title: draft.title.trim(),
      description: draft.description.trim(),
    });
    if (edit.value !== draft) return;
    points.value = points.value.map((p) =>
      p.id === draft.point.id ? result.knowledgePoint : p,
    );
    edit.value = undefined;
    cardIndex.value = 0;
    flipped.value = false;
    pointNotice.value = "已保存「" + result.knowledgePoint.title + "」。";
  } catch (cause) {
    if (edit.value === draft)
      editError.value = formatUserError(cause, "保存失败，请重试。");
  } finally {
    savingPoint.value = false;
  }
}
watch(
  () => selected.value?.id,
  () => {
    edit.value = undefined;
    pointNotice.value = "";
  },
);
const viewedPages = computed(
  () =>
    pages.value.filter((item) =>
      visited.value[materialId.value]?.includes(item.page),
    ).length,
);
watch([materialId, pageNumber], ([id, number]) => {
  selection.value = "";
  pickedText.value = "";
  clipMessage.value = "";
  if (!id || !pages.value.some((item) => item.page === number)) return;
  if (selected.value) {
    rememberReading(selected.value.id, id, number, {
      fileName: activeMaterial.value?.fileName,
      pageCount: activeMaterial.value?.pageCount,
    });
    if (
      !isCurrentPage(route.query) &&
      route.path === "/learning" &&
      !(
        route.query.chunk &&
        route.query.course === selected.value.id &&
        route.query.material === id &&
        route.query.page === String(number)
      )
    ) {
      void router.replace({
        path: "/learning",
        query: {
          ...route.query,
          course: selected.value.id,
          material: id,
          page: String(number),
          chunk: undefined,
          point: undefined,
        },
      });
    }
  }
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
  noteList.value.filter(
    (item) =>
      item.page === pageNumber.value ||
      regionsFor(item.id).some((r) => r.page === pageNumber.value),
  ),
);
const displayedPoints = computed(() =>
  pointsScope.value === "page"
    ? pagePoints.value
    : [
        ...pagePoints.value,
        ...points.value.filter((p) => !pagePoints.value.includes(p)),
      ],
);
const noteKey = computed(() => materialId.value + ":" + pageNumber.value);

const pageSearch = ref("");
const foundPages = computed(() => {
  const term = pageSearch.value.trim().toLocaleLowerCase();
  return term
    ? pages.value.filter((p) => p.text?.toLocaleLowerCase().includes(term))
    : [];
});
const regularOutline = browserState("ep-reader-outline", true, "localStorage");
const outlineOpen = computed({
  get: () => (taskMode.value ? taskOutline.value : regularOutline.value),
  set: (value: boolean) => {
    if (taskMode.value) taskOutline.value = value;
    else regularOutline.value = value;
  },
});
const taskScope = computed(() =>
  taskMode.value && readingTask.value && !pointsLoading.value
    ? buildTaskScope(readingTask.value, points.value)
    : undefined,
);
const currentTopic = computed(
  () =>
    taskScope.value &&
    activeTopic(
      taskScope.value,
      materialId.value,
      pageNumber.value,
      route.query.point,
      route.query.chunk,
    ),
);
const neighbors = computed(() => {
  const scope = taskScope.value,
    task = readingTask.value;
  if (!scope || !task) return;
  const index = scope.steps.findIndex((t) => t.id === currentTopic.value?.id);
  function at(n: number) {
    const item = scope?.steps[n];
    if (!item || !task) return;
    const source = item.pages[0];
    const to = studyLocation(task, currentPlanId.value, source, item.id);
    return to ? { item, source, to } : undefined;
  }
  return {
    previous: at(index - 1),
    next: at(index + 1),
    outside: index === -1,
  };
});

const sidebarWidth = browserState("ep-reader-sidewidth", 328, "localStorage");
const fit = ref<"width" | "page" | "custom">(
  taskMode.value ? "page" : "custom",
);
const foundPageOptions = computed(() =>
  foundPages.value.map((hit) => ({
    value: String(hit.page),
    label: `第 ${hit.page} 页`,
  })),
);
function stepSearchHit(delta: number) {
  const hits = foundPages.value;
  if (!hits.length) return;
  const idx = hits.findIndex((h) => h.page === pageNumber.value);
  const nextIdx =
    idx < 0
      ? delta > 0
        ? 0
        : hits.length - 1
      : (idx + hits.length + delta) % hits.length;
  searchPage(hits[nextIdx].page);
}
const backStack = ref<Array<{ material: string; page: number }>>([]);
watch(
  () => selected.value?.id,
  () => {
    backStack.value = [];
  },
);
function taskContext(material: string) {
  return taskMode.value &&
    readingTask.value?.sourceRefs.some(
      (ref) => ref.valid && ref.materialId === material,
    )
    ? { task: readingTask.value.taskKey, plan: currentPlanId.value }
    : {};
}
function saveLocation() {
  if (!materialId.value) return;
  backStack.value = [
    ...backStack.value.slice(-19),
    { material: materialId.value, page: pageNumber.value },
  ];
}
async function returnLocation() {
  const last = backStack.value.at(-1);
  if (!last) return;
  if (last.material === materialId.value) turnPage(last.page);
  else if (
    await router.push({
      path: "/learning",
      query: {
        course: selected.value?.id,
        ...taskContext(last.material),
        material: last.material,
        page: last.page,
      },
    })
  )
    return;
  backStack.value.pop();
}
function searchPage(n: number) {
  if (n !== pageNumber.value) saveLocation();
  turnPage(n);
}
function resizeSide(e: PointerEvent) {
  const el = e.currentTarget as HTMLElement;
  const x = e.clientX,
    width = sidebarWidth.value;
  el.setPointerCapture(e.pointerId);
  const prevSelect = document.body.style.userSelect;
  document.body.style.userSelect = "none";
  el.onpointermove = (event) => {
    sidebarWidth.value = Math.max(
      275,
      Math.min(520, width + x - event.clientX),
    );
  };
  el.onlostpointercapture = () => {
    el.onpointermove = null;
    document.body.style.userSelect = prevSelect;
  };
}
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
  () =>
    fit.value === "page"
      ? -1
      : fit.value === "width"
        ? 1
        : ((scale.value / 100) * preferences.value.fontSize) / 14,
  () =>
    activeNoteQuote.value ||
    pageSearch.value.trim() ||
    pageRemoteNotes.value.find(
      (item) => !regionsFor(item.id).length && item.quote,
    )?.quote ||
    "",
);
let locatingNote = false;
function scrollToQuote() {
  if (!locatingNote) return;
  if (regionsFor(activeNoteId.value).length) {
    const first = Array.from(
      rendered.value?.querySelectorAll<HTMLElement>(
        ".pdf-region[data-first=true]",
      ) ?? [],
    ).find((el) => el.dataset.note === activeNoteId.value);
    if (!first) return;
    locatingNote = false;
    first.scrollIntoView({ block: "center", inline: "center" });
    sourceNotice.value = "已定位至第 " + pageNumber.value + " 页的首个标注。";
    return;
  }
  if (!activeNoteQuote.value) return;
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
  pickedText.value = picked;
  clipMessage.value = "";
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
const locationDialog = ref<HTMLDialogElement>();
const locationPoint = ref<Point>();
function validSourcesOf(point: Point) {
  const pages = new Map<string, Schema["SourceRef"]>();
  for (const s of point.sources) {
    const key = s.materialId + ":" + s.page;
    if (s.valid && !pages.has(key)) pages.set(key, s);
  }
  return Array.from(pages.values());
}
function locatePoint(point: Point) {
  if (validSourcesOf(point).length <= 1) return openPoint(point);
  locationPoint.value = point;
  locationDialog.value?.showModal();
}
function openPointSource(
  point: Schema["KnowledgePoint"],
  preferred?: Schema["SourceRef"],
) {
  const source =
    (preferred?.valid ? preferred : undefined) ??
    point.sources.find(
      (s) =>
        s.valid &&
        s.materialId === materialId.value &&
        s.page === pageNumber.value,
    ) ??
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
  if (
    source.materialId !== materialId.value ||
    pageNumber.value !== source.page
  )
    saveLocation();
  if (source.materialId === materialId.value) {
    pageNumber.value = source.page;
    readerText.value?.scrollTo({ top: 0 });
    return;
  }
  void router.push({
    path: "/learning",
    query: {
      course: selected.value?.id,
      ...taskContext(source.materialId),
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
  const targetPage = typeof target === "number" ? target : notePage(target);
  const hasAreas =
    typeof target !== "number" && regionsFor(target.id).length > 0;
  if (
    typeof target !== "number" &&
    editingNoteId.value === target.id &&
    hasAreas
  ) {
    sourceNotice.value = "请先完成当前标注编辑。";
    return;
  }
  const quote =
    typeof target === "number"
      ? (excerpts.value[materialId.value + ":" + target] ?? "")
      : (target.quote ?? "");
  activeNoteId.value = typeof target === "number" ? "" : target.id;
  activeNoteQuote.value = hasAreas ? "" : quote;
  draw.value = false;
  companionVisible.value = true;
  pdfVisible.value = false;
  summaryVisible.value = false;
  tab.value = "notes";
  if (pages.value.some((item) => item.page === targetPage)) {
    if (pageNumber.value !== targetPage) saveLocation();
    pageNumber.value = targetPage;
  }
  await nextTick();
  if (hasAreas) {
    locatingNote = true;
    scrollToQuote();
    return;
  }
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
        noteList.value.some(
          (note) =>
            note.page === item.page ||
            regionsFor(note.id).some((r) => r.page === item.page),
        ),
      ),
);
const noteCount = computed(() =>
  mockEnabled ? markedPages.value.length : noteList.value.length,
);
const readerFontSize = computed(
  () => `${Math.round((preferences.value.fontSize * scale.value) / 100)}px`,
);

function changeCourse(id: string) {
  if (id !== selected.value?.id)
    void router.replace({ path: "/learning", query: { course: id } });
}
function changeMaterial(id: string) {
  const task = readingTask.value;
  const first = taskScope.value?.groups.find((g) => g.id === id)?.pages[0];
  if (first && task) {
    const to = studyLocation(task, currentPlanId.value, first);
    if (to) {
      void router.push(to);
      return;
    }
  }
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
  [activeMode, () => route.query.mode, () => route.query.view],
  ([mode, entryMode], previous) => {
    const selectedMode =
      previous?.[0] && mode !== previous[0] ? mode : (entryMode ?? mode);
    tab.value =
      selectedMode === "fragment"
        ? route.query.view === "cards"
          ? "cards"
          : "notes"
        : "points";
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
    previous,
    onCleanup,
  ) => {
    // 翻页写回网址时不重新拉取讲义，也不清空正在编辑的笔记。
    if (previous?.[4] === reload.value && isCurrentPage(route.query)) return;
    // Already validated task links within the open PDF only need a page turn.
    if (
      previous?.[4] === reload.value &&
      taskMode.value &&
      id === readingTask.value?.courseId &&
      requestedMaterial === materialId.value &&
      readingTask.value?.sourceRefs.some(
        (s) =>
          s.valid &&
          s.materialId === requestedMaterial &&
          s.chunkId === requestedChunk &&
          String(s.page) === requestedPage,
      ) &&
      pages.value.some((p) => String(p.page) === requestedPage)
    ) {
      summaryVisible.value = false;
      turnPage(Number(requestedPage));
      return;
    }
    cardIndex.value = 0;
    flipped.value = false;
    reviewedCardIds.value = [];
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
    if (!taskMode.value) pdfVisible.value = false;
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
        !requestedChunk && !resolvedPage
          ? recentReading(id, resolvedMaterial)
          : undefined;
      const resumed =
        recent &&
        (!resolvedMaterial || resolvedMaterial === recent.material) &&
        ready.find((item) => item.id === recent.material);
      if (!resolvedMaterial && recent && !resumed)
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
      if (route.query.restoreDraft === "1") {
        const savedDraft = getNoteDraftActivity(target.id);
        if (savedDraft) {
          companionVisible.value = true;
          tab.value = "notes";
          noteOrigin.value = { material: target.id, page: savedDraft.page };
          noteQuoteDraft.value = savedDraft.quote;
          noteTextDraft.value = savedDraft.text;
          noteComposerOpen.value = true;
          sourceNotice.value = `已恢复第 ${savedDraft.page} 页未保存的笔记草稿。`;
        }
        void router.replace({
          path: "/learning",
          query: { ...route.query, restoreDraft: undefined },
        });
      }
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
      if (active) points.value = loaded.filter((item) => item.included);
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
    const notes = [...res.items];
    while (notes.length < res.total && request === noteReadSequence) {
      const next = await listMaterialNotes(
        material,
        undefined,
        50,
        notes.length,
      );
      if (!next.items.length) break;
      notes.push(...next.items);
    }
    if (request === noteReadSequence && material === materialId.value)
      remoteNotes.value = notes;
  } catch (cause) {
    if (request === noteReadSequence && material === materialId.value)
      notesReadError.value = formatError(cause, "暂时无法读取笔记。");
  } finally {
    if (request === noteReadSequence) notesLoading.value = false;
  }
}

function saveAnswerDraft(text: string) {
  if (editingNoteId.value || noteBusy.value) {
    sourceNotice.value = "请先保存当前笔记，再摘录回答。";
    return;
  }
  if (!noteComposerOpen.value) openNoteComposer();
  else setMode("notes");
  if (noteTextDraft.value.length + text.length + 2 > 2000) {
    noteError.value = "回答超出笔记长度，请分段摘录。";
    return;
  }
  draw.value = false;
  noteTextDraft.value = [noteTextDraft.value, text]
    .filter(Boolean)
    .join("\n\n");
}
function openNoteComposer() {
  if (noteBusy.value || editingNoteId.value) return;
  pickedText.value = "";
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
  draftAreas.value = [];
  draw.value = !selection.value;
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
  if (!text || origin.material !== materialId.value) return;
  noteBusy.value = true;
  noteError.value = "";
  const signature = JSON.stringify([
    origin.material,
    origin.page,
    quote,
    text,
    draftAreas.value,
  ]);
  if (pendingNoteCreate?.signature !== signature) {
    pendingNoteCreate = { signature, key: crypto.randomUUID() };
  }
  try {
    const created = await createMaterialNote(origin.material, {
      page: origin.page,
      regions: [...draftAreas.value],
      quote,
      text,
      idempotencyKey: pendingNoteCreate.key,
    });
    if (origin.material !== materialId.value) return;

    remoteNotes.value = [created, ...remoteNotes.value];
    activeNoteId.value = created.id;
    activeNoteQuote.value = "";
    clearNoteDraftActivity(origin.material);
    stopDrawing();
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
  if (noteComposerOpen.value || editingNoteId.value) return;
  draftAreas.value = [...regionsFor(note.id)];
  draw.value = false;
  editingNoteId.value = note.id;
  editingNoteText.value = note.text;
  noteError.value = "";
}

async function saveEditNote(note: Schema["Note"]) {
  if (mockEnabled || noteBusy.value || !editingNoteText.value.trim()) return;
  noteBusy.value = true;
  noteError.value = "";
  try {
    const text = editingNoteText.value.trim(),
      regions = [...draftAreas.value];
    if (isLocal(note)) {
      const synced = await createMaterialNote(note.materialId, {
        page: note.page,
        text,
        regions,
        quote: note.quote,
        idempotencyKey: note.id,
      });
      if (note.materialId !== materialId.value) return;
      saveRegions(note.id, []);
      remoteNotes.value = [
        synced,
        ...remoteNotes.value.filter((n) => n.id !== synced.id),
      ];
      stopDrawing();
      return;
    }
    const updated = await updateMaterialNote(note.id, {
      revision: note.revision,
      text,
      regions,
    });
    if (note.materialId !== materialId.value) return;
    if (legacyRegions(note.id).length) saveRegions(note.id, []);
    stopDrawing();
    remoteNotes.value = remoteNotes.value.map((item) =>
      item.id === updated.id ? updated : item,
    );
    editingNoteId.value = "";
    editingNoteText.value = "";
  } catch (cause) {
    noteError.value = formatError(cause, "更新笔记失败。");
    if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
      await reloadRemoteNotes();
      noteError.value =
        "笔记已在其他地方修改，草稿已保留。请核对最新内容后再保存。";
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
    if (!isLocal(note)) await deleteMaterialNote(note.id, note.revision);
    if (note.materialId !== materialId.value) return;
    if (!saveRegions(note.id, []) && isLocal(note)) return;
    if (activeNoteId.value === note.id) {
      activeNoteId.value = "";
      activeNoteQuote.value = "";
    }
    remoteNotes.value = remoteNotes.value.filter((item) => item.id !== note.id);
    if (editingNoteId.value === note.id) stopDrawing();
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
  materials.value
    .filter(
      (item) =>
        !taskScope.value ||
        taskScope.value.groups.some((g) => g.id === item.id),
    )
    .map((item) => ({ value: item.id, label: item.fileName })),
);
const pageOptions = computed(() =>
  pages.value.map((item) => ({
    value: item.page,
    label: `第 ${item.page} 页`,
  })),
);
const zoomOptions = [90, 100, 110, 120, 130, 140].map((value) => ({
  value,
  label: `${value}%`,
}));
function selectScale(value: number) {
  scale.value = value;
  fit.value = "custom";
}
</script>

<template>
  <section aria-labelledby="reader-title">
    <header class="ep-page-head reader-header">
      <div class="reader-head-main">
        <h1 id="reader-title">
          {{
            summaryVisible && activeMaterial
              ? activeMaterial.fileName.replace(/\.pdf$/i, "") + " · 学习总结"
              : "在线学习"
          }}
        </h1>
        <div
          v-if="!summaryVisible && page && activeMaterial"
          class="reader-head-progress"
        >
          <span class="reader-mode-dot" :data-mode="activeMode"></span>
          <span class="reader-mode-label">{{
            studyModes[activeMode].label
          }}</span>
          <span class="reader-progress-text"
            >{{ pageIndex + 1 }} / {{ pages.length }}</span
          >
          <progress
            class="ep-meter reader-head-meter"
            aria-label="阅读位置"
            :value="pageIndex + 1"
            :max="pages.length"
          />
        </div>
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
        <div
          v-if="page && activeMaterial"
          class="ep-actions reader-pane-toggles"
        >
          <button
            type="button"
            class="ep-btn-sm reader-toggle-btn"
            :aria-pressed="outlineOpen"
            @click="outlineOpen = !outlineOpen"
          >
            {{ outlineOpen ? "收起目录" : "展开目录" }}
          </button>
          <button
            type="button"
            class="ep-btn-sm reader-toggle-btn"
            :aria-expanded="companionVisible"
            aria-controls="reader-companion"
            @click="companionVisible = !companionVisible"
          >
            {{ companionVisible ? "收起侧栏" : "展开侧栏" }}
          </button>
          <button
            v-if="backStack.length"
            type="button"
            class="ep-btn-sm"
            @click="returnLocation"
          >
            返回第 {{ backStack.at(-1)?.page }} 页
          </button>
        </div>
      </div>
    </header>
    <ReadingTask
      v-if="
        !mockEnabled &&
        selected &&
        materialId &&
        typeof route.query.plan === 'string' &&
        typeof route.query.task === 'string'
      "
      :plan="route.query.plan"
      :task-key="route.query.task"
      @loaded="readingTask = $event"
      :course="selected.id"
      :material="materialId"
    />
    <p v-if="warning" class="ep-error" role="alert">{{ warning }}</p>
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
            <ul class="ep-list map-branches ep-scroll-list">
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
          <ul v-else class="ep-grid ep-list ep-scroll-list">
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
            v-if="!noteList.length && !notesLoading && !notesReadError"
            class="ep-empty"
          >
            暂无笔记。
          </p>
          <ul v-if="noteList.length" class="ep-grid ep-list ep-scroll-list">
            <li
              v-for="note in noteList"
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
      <div
        class="reader-grid"
        :style="{ '--side-width': sidebarWidth + 'px' }"
        :data-outline="outlineOpen"
        :class="{
          'reader-expanded': !companionVisible,
          'task-layout': taskMode && outlineOpen,
        }"
      >
        <nav
          v-if="taskMode"
          v-show="outlineOpen"
          class="task-outline"
          aria-label="本次复习清单"
        >
          <p v-if="pointsError" class="ep-error">
            {{ pointsError }} <button @click="pointsReload++">重试</button>
          </p>
          <TaskDirectory
            v-if="readingTask && taskScope"
            :task="readingTask"
            :scope="taskScope"
            :plan="currentPlanId"
            :material="materialId"
            :page="pageNumber"
          />
          <p v-else class="ep-banner">
            {{ pointsLoading ? "正在整理知识点…" : "请核对任务与资料状态" }}
          </p>
        </nav>
        <nav
          v-else
          v-show="outlineOpen"
          class="ep-card reader-outline"
          aria-label="资料页码"
        >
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
        <article class="ep-card reader-pane" :class="{ 'task-pane': taskMode }">
          <div class="reader-toolbar">
            <div class="reader-toolbar-left">
              <span class="ep-row reader-page-title"
                ><Reading class="ep-icon" aria-hidden="true" /><strong>{{
                  "第 " + pageNumber + " 页"
                }}</strong
                ><small
                  v-if="pagePoints[0]"
                  class="reader-page-point"
                  :title="pagePoints[0].title"
                  >{{ pagePoints[0].title }}</small
                ></span
              >
              <div class="reader-search-group">
                <input
                  type="search"
                  v-model="pageSearch"
                  class="ep-control reader-search-input"
                  placeholder="搜索本份资料"
                  aria-label="搜索本份资料"
                  @keydown.enter.prevent="
                    foundPages[0] && searchPage(foundPages[0].page)
                  "
                />
                <small v-if="pageSearch.trim()" class="reader-search-meta">{{
                  foundPages.length
                    ? "匹配 " + foundPages.length + " 页"
                    : "无匹配"
                }}</small>
                <template v-if="foundPages.length">
                  <button
                    v-if="foundPages.length > 1"
                    type="button"
                    class="ep-btn-sm"
                    @click="stepSearchHit(-1)"
                  >
                    上一页
                  </button>
                  <AppSelect
                    class="search-hit-select"
                    aria-label="搜索结果页"
                    placeholder="匹配页"
                    :model-value="
                      foundPages.some((p) => p.page === pageNumber)
                        ? String(pageNumber)
                        : ''
                    "
                    :options="foundPageOptions"
                    @change="searchPage(Number($event))"
                  />
                  <button
                    v-if="foundPages.length > 1"
                    type="button"
                    class="ep-btn-sm"
                    @click="stepSearchHit(1)"
                  >
                    下一页
                  </button>
                </template>
              </div>
            </div>
            <div class="reader-toolbar-right">
              <div
                class="ep-actions reader-zoom-group"
                role="group"
                aria-label="正文字号与缩放"
              >
                <template v-if="!mockEnabled">
                  <button
                    type="button"
                    class="reader-fit-btn"
                    :aria-pressed="fit === 'width'"
                    @click="fit = 'width'"
                  >
                    适合宽度
                  </button>
                  <button
                    type="button"
                    class="reader-fit-btn"
                    :aria-pressed="fit === 'page'"
                    @click="fit = 'page'"
                  >
                    整页
                  </button>
                </template>
                <button
                  type="button"
                  aria-label="减小字号"
                  :disabled="scale <= 90"
                  @click="
                    fit = 'custom';
                    scale -= 10;
                  "
                >
                  A−
                </button>
                <AppSelect
                  class="reader-zoom-select"
                  aria-label="正文缩放比例"
                  :model-value="scale"
                  :options="zoomOptions"
                  @change="selectScale(Number($event))"
                />
                <button
                  type="button"
                  aria-label="增大字号"
                  :disabled="scale >= 140"
                  @click="
                    fit = 'custom';
                    scale += 10;
                  "
                >
                  A+
                </button>
              </div>
              <div class="ep-actions reader-doc-actions">
                <button
                  v-if="!pickedText || !selection"
                  type="button"
                  class="tone-amber"
                  :aria-pressed="mockEnabled ? marked && !selection : false"
                  @mousedown.prevent
                  @click="toggleMark"
                >
                  <Star class="ep-icon" aria-hidden="true" />{{
                    !mockEnabled ? "记笔记" : marked ? "已标注" : "标注重点"
                  }}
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
                  title="在新标签页打开原 PDF"
                  >新标签打开</a
                >
              </div>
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
            title="正文获焦时可按 ← / → 翻页"
            aria-label="当前页正文，使用左右方向键翻页"
            @keydown="handleReaderKeydown"
          >
            <div
              class="reader-sheet"
              :class="{ 'reader-original': !mockEnabled }"
            >
              <div v-if="mockEnabled" class="ep-card-head reader-sheet-head">
                <h2>
                  {{ pagePoints[0]?.title ?? "第 " + page.page + " 页" }}
                </h2>
                <span class="reader-sheet-meta"
                  >{{ selected?.name }} · P.{{ page.page }} /
                  {{ pages.length }}</span
                >
              </div>
              <div
                v-if="pickedText && !drawing"
                role="group"
                aria-label="选文操作"
                class="ep-actions selection-tools"
              >
                <button
                  v-if="selection"
                  class="ep-btn-sm"
                  @mousedown.prevent
                  @click="toggleMark"
                >
                  {{ mockEnabled ? "标注选中文本" : "摘录并记笔记" }}
                </button>
                <button
                  v-if="!mockEnabled"
                  @mousedown.prevent
                  @click="askSelection"
                >
                  询问 AI</button
                ><button @mousedown.prevent @click="copySelection">复制</button
                ><small v-if="clipMessage" role="status">{{
                  clipMessage
                }}</small
                ><button
                  type="button"
                  class="ep-btn-sm"
                  aria-label="关闭选文操作"
                  @click="clearSelection"
                >
                  ×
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
                  @pointerup="!drawing && captureSelection()"
                  @keyup="!drawing && captureSelection()"
                ></div>
                <PdfRegions
                  v-if="
                    rendered && rendered.dataset.page === String(pageNumber)
                  "
                  :surface="rendered"
                  :page="pageNumber"
                  :mode="drawing"
                  :marks="marks"
                  :active="activeNoteId"
                  @pick="pickArea"
                />
                <p v-if="pdfState === 'image'" class="ep-muted">
                  此页没有可选文字，仍可框选标注。答疑需要手动输入问题。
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
            </div>
          </div>
          <div
            v-if="page && pageIndex === pages.length - 1"
            class="reader-finish"
          >
            <div class="reader-finish-status">
              <CircleCheck class="ep-icon" aria-hidden="true" />
              <strong>已到末页</strong>
            </div>
            <button
              class="primary"
              type="button"
              @click="summaryVisible = true"
            >
              学习总结
            </button>
          </div>
          <div class="ep-card-head reader-pagination">
            <button
              type="button"
              :disabled="pageIndex <= 0"
              @click="turnPage(pages[pageIndex - 1]?.page)"
            >
              <ArrowLeft class="ep-icon" aria-hidden="true" />上一页
            </button>
            <div class="reader-pagination-center">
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
              <span class="reader-key-hint">可按 ← / → 翻页</span>
            </div>
            <button
              type="button"
              :disabled="pageIndex >= pages.length - 1"
              @click="turnPage(pages[pageIndex + 1]?.page)"
            >
              下一页<ArrowRight class="ep-icon" aria-hidden="true" />
            </button>
          </div>
          <div v-if="neighbors && taskScope?.steps.length" class="topic-nav">
            <RouterLink
              v-if="neighbors.previous"
              class="ep-button"
              :to="neighbors.previous.to"
              >← 上一知识点</RouterLink
            >
            <button v-else disabled>上一知识点</button>
            <template v-if="neighbors.next">
              <div>
                <small
                  >{{
                    neighbors.next.source.materialId !== materialId
                      ? "下一份资料"
                      : "即将查看"
                  }}
                  · {{ neighbors.next.source.fileName }}</small
                >
                <strong
                  >{{ neighbors.next.item.title }} · 第
                  {{ neighbors.next.source.page }} 页</strong
                >
              </div>
              <RouterLink class="ep-button primary" :to="neighbors.next.to"
                >{{
                  neighbors.outside
                    ? "回到清单首项"
                    : neighbors.next.source.materialId !== materialId
                      ? "切换资料并继续"
                      : "下一知识点"
                }}
                →</RouterLink
              >
            </template>
            <template v-else
              ><small>已到清单末尾</small
              ><RouterLink
                class="ep-button"
                :to="{
                  path: '/plan',
                  query: { task: readingTask?.taskKey, details: '1' },
                }"
                >返回任务详情</RouterLink
              ></template
            >
          </div>
        </article>
        <aside
          v-show="companionVisible"
          id="reader-companion"
          class="ep-card reader-companion"
        >
          <div
            class="resize-edge"
            title="拖动调整侧栏宽度"
            @pointerdown="resizeSide"
          ></div>
          <div class="ep-tabs" role="group" aria-label="阅读助手视图">
            <button
              v-for="(label, id) in tabs"
              :key="id"
              type="button"
              :aria-pressed="tab === id"
              @click="setMode(id)"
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
            <button
              v-if="cards.length"
              :aria-pressed="tab === 'cards'"
              @click="tab = 'cards'"
            >
              知识卡片
            </button>
            <button
              v-if="!mockEnabled"
              :aria-pressed="tab === 'qa'"
              @click="setMode('qa')"
            >
              AI 答疑
            </button>
          </div>
          <div
            class="region-controls"
            v-if="
              !mockEnabled &&
              tab === 'notes' &&
              (noteComposerOpen || editingNoteId)
            "
          >
            <button
              type="button"
              class="ep-btn-sm"
              :class="draw ? 'tone-teal' : ''"
              :aria-pressed="draw"
              @click="draw = !draw"
            >
              {{ draw ? "取消框选" : "框选标注" }}
            </button>
            <button
              v-if="draftAreas.length"
              type="button"
              class="ep-btn-sm"
              :disabled="noteBusy"
              @click="undoArea"
            >
              撤销上一框
            </button>
            <small
              >已标注 {{ draftAreas.length }} 处 ·
              {{ draw ? "可连续拖框，支持跨页" : "可直接选择文字" }}。</small
            >
          </div>
          <div
            v-if="draftAreas.length && tab === 'notes'"
            class="ep-actions area-list"
          >
            <span v-for="(area, i) in draftAreas" :key="i"
              ><button type="button" @click="turnPage(area.page)">
                第 {{ area.page }} 页 · 框 {{ i + 1 }}</button
              ><button
                :aria-label="'移除第' + (i + 1) + '处标注'"
                :disabled="noteBusy"
                @click="draftAreas.splice(i, 1)"
              >
                ×
              </button></span
            >
          </div>
          <ReadingQuestion
            @note="saveAnswerDraft"
            v-if="!mockEnabled && selected"
            v-show="tab === 'qa'"
            :key="selected.id"
            :course="selected"
            v-model="question"
          />
          <div class="ep-fields reader-flash" v-if="tab === 'cards'">
            <template v-if="card">
              <div class="ep-card-head">
                <small
                  >知识卡片 · {{ cardIndex + 1 }} / {{ cards.length }}</small
                >
                <span class="ep-badge"
                  >本轮已回顾 {{ reviewedCardCount }} / {{ cards.length }}</span
                >
              </div>
              <h3>{{ card.title }}</h3>
              <KnowledgeText v-if="flipped" :text="card.description" />
              <button @click="toggleCardFlip">
                {{ flipped ? "收起解释" : "查看解释" }}
              </button>
              <button
                v-if="validSourcesOf(card).length"
                @click="openPoint(card)"
              >
                查看来源页
              </button>
              <div v-if="cards.length > 1" class="ep-actions">
                <button @click="moveCard(-1)">上一张</button
                ><button @click="moveCard(1)">下一张</button>
              </div>
              <div
                v-if="
                  reviewedCardCount > 0 && reviewedCardCount === cards.length
                "
                class="ep-banner ep-fields"
                role="status"
              >
                <strong
                  >本轮已回顾全部 {{ reviewedCardCount }} 张知识卡片</strong
                >
                <div class="ep-actions">
                  <RouterLink
                    class="ep-button ep-btn-sm primary"
                    :to="{
                      path: '/assessment',
                      query: { course: selected?.id, minutes: '5' },
                    }"
                    >来个快速小测</RouterLink
                  >
                  <RouterLink class="ep-button ep-btn-sm" to="/"
                    >返回概览</RouterLink
                  >
                </div>
              </div>
            </template>
            <p v-else>
              {{ pointsLoading ? "读取中…" : "暂无可回顾的知识卡片。" }}
            </p>
          </div>
          <template v-else-if="tab === 'points'">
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
            <dialog
              ref="locationDialog"
              class="ep-dialog locate-dialog"
              aria-label="选择知识点来源"
            >
              <div v-if="locationPoint" class="ep-fields">
                <h3>定位「{{ locationPoint.title }}」</h3>
                <button
                  v-for="source in validSourcesOf(locationPoint)"
                  :key="source.chunkId"
                  type="button"
                  @click="
                    locationDialog?.close();
                    openPointSource(locationPoint, source);
                  "
                >
                  {{ source.fileName.replace(/\.pdf$/i, "") }} P{{
                    source.page
                  }}
                </button>
                <button type="button" @click="locationDialog?.close()">
                  取消
                </button>
              </div>
            </dialog>
            <p v-if="pointNotice" role="status" class="ep-muted">
              {{ pointNotice }}
            </p>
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
                <div class="eyebrow">{{ point.chapter || "未分类" }}</div>
                <form
                  v-if="edit && edit.point.id === point.id"
                  class="point-edit ep-fields"
                  @submit.prevent="savePoint"
                >
                  <label
                    >标题<input
                      v-model="edit.title"
                      required
                      maxlength="120"
                      :disabled="savingPoint"
                  /></label>
                  <label
                    >说明（Markdown）<textarea
                      v-model="edit.description"
                      rows="4"
                      maxlength="2000"
                      :disabled="savingPoint"
                    />
                  </label>
                  <div v-if="edit.description.trim()">
                    <small class="ep-muted">说明预览</small
                    ><KnowledgeText :text="edit.description" />
                  </div>
                  <p v-if="editError" role="alert" class="ep-error">
                    {{ editError }}
                  </p>
                  <div class="ep-actions">
                    <button
                      class="primary ep-btn-sm"
                      :disabled="savingPoint || !edit.title.trim()"
                    >
                      {{ savingPoint ? "保存中…" : "保存" }}
                    </button>
                    <button
                      type="button"
                      class="ep-btn-sm"
                      :disabled="savingPoint"
                      @click="edit = undefined"
                    >
                      取消
                    </button>
                  </div>
                </form>
                <template v-else>
                  <h3>{{ point.title }}</h3>
                  <KnowledgeText
                    v-if="point.description"
                    :text="point.description"
                  />
                  <small
                    v-if="!validSourcesOf(point).length"
                    class="ep-muted"
                    >{{
                      point.sources.length ? "来源已失效" : "暂无可用资料来源"
                    }}</small
                  >
                  <div class="point-tools">
                    <button
                      type="button"
                      class="ep-btn-sm tone-teal"
                      :disabled="!validSourcesOf(point).length"
                      :title="
                        validSourcesOf(point)
                          .map((s) => s.fileName + ' P' + s.page)
                          .join('、')
                      "
                      @click="locatePoint(point)"
                    >
                      定位
                    </button>
                    <template v-if="!mockEnabled">
                      <button
                        type="button"
                        class="ep-btn-sm"
                        :disabled="savingPoint"
                        @click="editPoint(point)"
                      >
                        编辑
                      </button>
                      <KnowledgeDelete
                        :point="point"
                        :disabled="savingPoint"
                        @deleted="pointDeleted"
                      />
                    </template>
                  </div>
                </template>
              </li>
            </ul>
          </template>
          <template v-else-if="tab === 'notes'">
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
              v-if="!mockEnabled && !noteComposerOpen && !editingNoteId"
              class="reader-note-actions"
            >
              <button
                type="button"
                class="primary"
                :disabled="noteBusy"
                @click="newNote"
              >
                ＋ 新建笔记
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
                <p class="ep-muted">可框选原文标注重点，或选择下方摘录。</p>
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
                  :disabled="noteBusy || !noteTextDraft.trim()"
                >
                  {{ noteBusy ? "保存中…" : "保存笔记" }}
                </button>
                <button type="button" :disabled="noteBusy" @click="stopDrawing">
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
                  !noteList.length &&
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
                  v-for="note in noteList"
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
                      定位第 {{ notePage(note) }} 页{{
                        regionsFor(note.id).length
                          ? ` · ${regionsFor(note.id).length} 处`
                          : ""
                      }}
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
                          :disabled="
                            noteBusy || noteComposerOpen || !!editingNoteId
                          "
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
                        @click="stopDrawing"
                      >
                        取消
                      </button>
                    </div>
                  </form>
                  <button
                    v-else
                    type="button"
                    class="reader-note-text note-jump"
                    @click="openNote(note)"
                    :aria-label="'定位笔记：' + note.text"
                  >
                    {{ note.text }}
                  </button>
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
          >{{ selected ? "去上传资料" : "前往我的课程" }}</RouterLink
        >
      </div>
    </article>
  </section>
</template>

<style scoped>
.reader-zoom-select {
  width: 82px;
  min-width: 82px;
}
.reader-zoom-select :deep(.el-select__wrapper),
.search-hit-select :deep(.el-select__wrapper) {
  min-height: var(--control-sm);
  padding: 2px 8px;
  font-size: var(--text-caption);
}
.search-hit-select {
  width: 98px;
  min-width: 92px;
}
.region-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 4px;
}
.region-controls small {
  width: 100%;
  color: var(--muted);
  line-height: 1.65;
}

.reader-flash {
  padding: 18px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}
.reader-companion > .ep-tabs {
  flex-wrap: wrap;
  gap: 4px;
}
.selection-tools {
  position: fixed;
  bottom: 26px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 32;
  padding: 8px 12px;
  background: var(--surface-elevated);
  border: 1px solid var(--line);
  box-shadow: var(--float-shadow);
  border-radius: 10px;
}

.reader-companion .note-jump {
  background: transparent;
  padding: 4px 0;
  border: 0;
  text-align: left;
  width: 100%;
  color: var(--ink);
  white-space: pre-wrap;
  line-height: 1.6;
  overflow-wrap: anywhere;
  box-shadow: none;
}
.reader-companion .note-jump:hover {
  color: var(--accent);
  text-decoration: underline;
}
.reader-empty-state {
  display: grid;
  justify-items: start;
  gap: 18px;
}
.reader-empty-state h2,
.reader-empty-state .ep-actions {
  margin: 0;
}
.reader-header {
  margin-bottom: 12px;
  gap: 10px 14px;
}
.reader-head-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}
.reader-head-progress {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface);
  font-size: var(--text-caption);
  color: var(--muted);
}
.reader-mode-label {
  font-weight: 600;
  color: var(--ink);
  white-space: nowrap;
}
.reader-progress-text {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.reader-head-meter {
  width: 68px;
  min-width: 56px;
}
.reader-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 14px;
}
.reader-controls label:not(.reader-material-select) {
  width: clamp(176px, 14vw, 224px);
}
.reader-controls .reader-material-select {
  width: clamp(210px, 19vw, 310px);
}
.reader-pane-toggles {
  gap: 6px;
}
.reader-toggle-btn[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  border-color: var(--soft-line);
}
.reader-mode-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: var(--focus);
  flex: none;
}
.reader-mode-dot[data-mode="fragment"] {
  background: #ac7229;
}
.reader-mode-dot[data-mode="sprint"] {
  background: #b04f50;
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
.reader-finish,
.reader-pagination {
  padding: 8px 12px;
}
.reader-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  background: var(--surface-alt);
}
.reader-toolbar-left,
.reader-toolbar-right,
.reader-search-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  min-width: 0;
}
.reader-page-title {
  gap: 6px;
  white-space: nowrap;
}
.reader-page-point {
  max-width: min(22ch, 18vw);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: var(--text-caption);
}
.reader-search-input {
  width: clamp(138px, 14vw, 196px);
  min-height: var(--control-sm);
  padding: 4px 10px;
  font-size: var(--text-caption);
}
.reader-search-meta {
  color: var(--muted);
  font-size: var(--text-caption);
  white-space: nowrap;
}
.reader-zoom-group,
.reader-doc-actions {
  gap: 6px;
}
.reader-fit-btn[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  border-color: var(--soft-line);
}
.reader-pagination-center {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}
.reader-key-hint {
  color: var(--muted);
  font-size: var(--text-caption);
  white-space: nowrap;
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
  min-height: min(68vh, 760px);
  border: 1px solid var(--line);
  background: var(--surface);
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
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
  border-bottom: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
.reader-finish-status {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.reader-finish-status .ep-icon {
  color: var(--accent);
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
  border-radius: var(--radius-sm);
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
  grid-template-columns: minmax(0, 1fr);
  gap: 6px;
}
.locate-dialog {
  width: min(420px, 90vw);
  max-height: 70vh;
  overflow: auto;
  padding: 20px;
  overflow-wrap: anywhere;
}
.locate-dialog button {
  white-space: normal;
  height: auto;
  overflow-wrap: anywhere;
}
.point-tools {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-top: 6px;
}
.point-tools > button {
  min-width: 0;
  padding-inline: 4px;
}
.point-edit input,
.point-edit textarea {
  width: 100%;
}
.reader-point-card {
  overflow-wrap: anywhere;
  min-width: 0;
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
  .reader-key-hint,
  .reader-page-point {
    display: none;
  }
}
.reader-original {
  max-width: none;
  padding: 0;
  min-height: 0;
  display: block;
}
.reader-original .pdf-stage {
  grid-column: 1/-1;
  min-height: 260px;
}
.reader-original .pdf-stage p {
  margin-block: 10px;
}
.reader-original .pdf-stage:has(.pdf-host:empty) {
  text-align: center;
  padding-top: 60px;
}
.area-list {
  max-height: 100px;
  overflow: auto;
  flex-wrap: wrap;
}
.area-list button {
  font-size: 12px;
  padding: 3px 6px;
  min-height: 26px;
}
@media (min-width: 1050px) {
  .reader-grid {
    grid-template-columns: 145px minmax(0, 1fr) min(var(--side-width), 38vw);
  }
  .reader-grid[data-outline="false"] {
    grid-template-columns: minmax(0, 1fr) min(var(--side-width), 38vw);
  }
  .reader-grid.reader-expanded[data-outline="false"] {
    grid-template-columns: minmax(0, 1fr);
  }
  .resize-edge {
    position: absolute;
    left: 0;
    top: 0;
    width: 7px;
    height: 100%;
    cursor: col-resize;
    touch-action: none;
  }
  .resize-edge:hover {
    background: var(--line);
  }
}
.topic-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px;
  flex-wrap: wrap;
  border-top: 1px solid var(--line);
}
.topic-nav div {
  flex: 1;
  min-width: 130px;
  text-align: right;
  overflow-wrap: anywhere;
}
.topic-nav strong {
  display: block;
  font-size: 14px;
}
.task-outline {
  position: sticky;
  top: 78px;
  min-width: 0;
}
.reader-grid.task-layout.reader-expanded {
  grid-template-columns: clamp(260px, 24vw, 340px) minmax(0, 1fr);
}
@media (min-width: 1250px) {
  .reader-grid.task-layout:not(.reader-expanded) {
    grid-template-columns: clamp(250px, 21vw, 315px) minmax(0, 1fr) min(
        var(--side-width),
        29vw
      );
  }
}
@media (max-width: 1249px) {
  .reader-grid.task-layout:not(.reader-expanded) .task-outline {
    position: static;
    grid-column: 1/-1;
  }
  .reader-grid.task-layout:not(.reader-expanded) {
    grid-template-columns: minmax(0, 1fr) 275px;
  }
  .task-layout:not(.reader-expanded) :deep(.compact .entries) {
    max-height: 28dvh;
  }
}
@media (max-width: 850px) {
  .reader-grid.task-layout.task-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .task-layout .task-outline {
    position: static;
  }
  .task-layout .reader-pane,
  .task-layout .reader-companion {
    grid-column: 1;
  }
  .topic-nav div {
    text-align: left;
    order: -1;
    flex-basis: 100%;
  }
}
@media (min-width: 851px) {
  .task-pane .reader-paper,
  .task-pane .reader-pdf {
    max-height: clamp(320px, calc(100dvh - 420px), 740px);
    overflow: auto;
    scrollbar-width: thin;
  }
  .task-pane .reader-pdf {
    min-height: clamp(320px, calc(100dvh - 420px), 740px);
  }
}
</style>
