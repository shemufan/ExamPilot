<script setup lang="ts">
import {
  ArrowLeft,
  ArrowRight,
  CircleCheck,
  Collection,
  Connection,
  DataAnalysis,
  Reading,
  Star,
} from "@element-plus/icons-vue";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { mockEnabled } from "../../api";
import {
  getMaterialPdfUrl,
  getSource,
  listKnowledge,
  listMaterials,
  listPages,
} from "../materials/data";
import { useCourses } from "../../workspace/courses";
import { activeMode, studyModes } from "../../workspace/preferences";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";

type Schema = components["schemas"];
const route = useRoute();
const router = useRouter();
const {
  courses,
  selected,
  select,
  refresh,
  error: coursesError,
  loading: coursesLoading,
} = useCourses();
const materials = ref<Schema["Material"][]>([]);
const activeMaterial = ref<Schema["Material"] | null>(null);
const pages = ref<Schema["MaterialPage"][]>([]);
const points = ref<Schema["KnowledgePoint"][]>([]);
const pageNumber = ref(1);
const tab = ref<"points" | "notes">("points");
const summaryVisible = ref(false);
const companionVisible = ref(true);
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
  notes: "我的重点",
} as const;
const notes = ref<string[]>([]);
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
const noteKey = computed(() => materialId.value + ":" + pageNumber.value);
const highlight = computed(() => {
  const text = page.value?.text;
  const excerpt = excerpts.value[noteKey.value];
  const start = text && excerpt ? text.indexOf(excerpt) : -1;
  return start >= 0 && text && excerpt
    ? {
        before: text.slice(0, start),
        excerpt,
        after: text.slice(start + excerpt.length),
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
function captureSelection() {
  const selectedText = window.getSelection();
  selection.value =
    selectedText?.anchorNode &&
    selectedText.focusNode &&
    content.value?.contains(selectedText.anchorNode) &&
    content.value?.contains(selectedText.focusNode)
      ? selectedText.toString().trim().slice(0, 320)
      : "";
}
function openPoint(point: Schema["KnowledgePoint"]) {
  const source = point.sources.find(
    (item) => item.valid && item.materialId === materialId.value,
  );
  if (source) turnPage(source.page);
  summaryVisible.value = false;
  tab.value = "points";
}
function openNote(pageNumber: number) {
  turnPage(pageNumber);
  summaryVisible.value = false;
  tab.value = "notes";
}
const marked = computed(() => notes.value.includes(noteKey.value));
const markedPages = computed(() =>
  pages.value.filter((item) =>
    notes.value.includes(materialId.value + ":" + item.page),
  ),
);
function changeCourse(id: string) {
  if (id === selected.value?.id) return;
  select(id);
  void router.replace({ path: "/learning" });
}
function changeMaterial(id: string) {
  void router.replace({ path: "/learning", query: { material: id } });
}
function turnPage(number?: number) {
  if (
    number === undefined ||
    number === pageNumber.value ||
    !pages.value.some((item) => item.page === number)
  )
    return;
  pageNumber.value = number;
  readerText.value?.scrollTo({ top: 0 });
}
function retry() {
  void refresh();
  reload.value++;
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
    materials.value = [];
    activeMaterial.value = null;
    summaryVisible.value = false;
    error.value = "";
    sourceNotice.value = "";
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
            sourceNotice.value =
              "该原文引用来源已失效（原资料已删除或重新处理），已为你展示当前课程可用资料。";
          } else {
            resolvedMaterial = source.materialId;
            resolvedPage = source.page;
          }
        } catch {
          if (!active) return;
          sourceNotice.value =
            "该原文引用来源已不可访问，已为你展示当前课程可用资料。";
        }
      }
      const ready = (await listMaterials(id)).filter(
        (item) => item.status === "ready",
      );
      if (!active) return;
      materials.value = ready;
      const target = resolvedMaterial
        ? ready.find((item) => item.id === resolvedMaterial)
        : ready[0];
      if (!target) {
        if (resolvedMaterial)
          error.value =
            "所请求的资料不在当前课程中，或尚不可阅读。请选择其他资料。";
        return;
      }
      const [nextPages, nextPoints] = await Promise.all([
        listPages(target.id, target.pageCount),
        listKnowledge(id),
      ]);
      if (!active) return;
      activeMaterial.value = target;
      pages.value = nextPages;
      points.value = nextPoints;
      const requested = resolvedPage ?? nextPages[0]?.page;
      pageNumber.value =
        nextPages.find((item) => item.page === requested)?.page ??
        nextPages[0]?.page ??
        1;
    } catch (cause) {
      if (active)
        error.value = cause instanceof Error ? cause.message : "正文暂不可用。";
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);
function toggleMark() {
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
</script>

<template>
  <section aria-labelledby="reader-title">
    <header class="ep-page-head">
      <div>
        <div class="eyebrow">
          {{ summaryVisible ? "LEARNING SUMMARY" : "ONLINE LEARNING" }}
        </div>
        <h1 id="reader-title">
          {{
            summaryVisible && activeMaterial
              ? activeMaterial.fileName.replace(/\.pdf$/i, "") + " · 学习总结"
              : "在线学习"
          }}
        </h1>
        <p class="intro">
          {{
            summaryVisible
              ? "按章节回顾已关联知识点，打开原文核对重点标注。"
              : "在资料正文旁查看关联知识点，标注重点并生成阅读回顾。"
          }}
        </p>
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
          <select
            class="ep-control"
            :value="selected?.id"
            @change="changeCourse(($event.target as HTMLSelectElement).value)"
          >
            <option
              v-for="course in courses"
              :key="course.id"
              :value="course.id"
            >
              {{ course.name }}
            </option>
          </select>
        </label>
        <label v-if="materials.length" class="ep-course-select"
          >资料
          <select
            class="ep-control"
            :value="materialId"
            @change="changeMaterial(($event.target as HTMLSelectElement).value)"
          >
            <option v-if="!materialId" value="" disabled>选择资料</option>
            <option v-for="item in materials" :key="item.id" :value="item.id">
              {{ item.fileName }}
            </option>
          </select>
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
            <div class="ep-kicker">KNOWLEDGE MAP</div>
            <h2>知识结构图</h2>
          </header>
          <p v-if="!chapters.length" class="ep-empty">
            这份资料暂无关联知识点。
          </p>
          <template v-else>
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
                  type="button"
                  @click="openPoint(point)"
                >
                  {{ point.title }}
                </button>
              </li>
            </ul>
          </template>
        </article>
        <article class="ep-card">
          <div class="ep-kicker">READING REVIEW</div>
          <h2>阅读覆盖</h2>
          <dl class="summary-metrics">
            <div>
              <dt>查看过的页码</dt>
              <dd>{{ viewedPages }} / {{ pages.length }}</dd>
              <progress
                class="ep-meter"
                aria-label="查看过的页码"
                :value="viewedPages"
                :max="pages.length"
              />
            </div>
            <div>
              <dt>已标注的页码</dt>
              <dd>{{ markedPages.length }} / {{ pages.length }}</dd>
              <progress
                class="ep-meter"
                aria-label="已标注的页码"
                :value="markedPages.length"
                :max="pages.length"
              />
            </div>
            <div>
              <dt>关联知识点</dt>
              <dd>{{ materialPoints.length }} 项</dd>
            </div>
          </dl>
          <p class="ep-banner">
            阅读覆盖依据当前标签页访问记录。可按知识点返回原文核对。
          </p>
        </article>
      </div>
      <article class="ep-card summary-notes">
        <div class="ep-kicker">MY HIGHLIGHTS</div>
        <h2>我的重点回顾</h2>
        <p v-if="!markedPages.length" class="ep-empty">
          暂无重点标注。可以返回正文，选择一段文字或标记整页。
        </p>
        <ul v-else class="ep-grid ep-list">
          <li v-for="item in markedPages" :key="item.page" class="ep-row-card">
            <button type="button" @click="openNote(item.page)">
              查看第 {{ item.page }} 页重点
            </button>
            <p class="reader-note-text">
              {{ excerpts[materialId + ":" + item.page] || item.text }}
            </p>
          </li>
        </ul>
      </article>
    </template>
    <template v-else-if="page && activeMaterial">
      <div class="ep-card reader-context">
        <div class="ep-row">
          <span class="reader-mode-dot" :data-mode="activeMode"></span
          ><strong>{{ studyModes[activeMode].label }}</strong
          ><small>{{
            activeMode === "fragment"
              ? "快速回顾重点"
              : activeMode === "sprint"
                ? "优先复习"
                : "对照正文学习"
          }}</small>
        </div>
        <div class="reader-progress">
          <span>阅读位置 {{ pageIndex + 1 }}/{{ pages.length }}</span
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
          {{ companionVisible ? "收起阅读助手" : "展开阅读助手" }}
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
              <h2>资料目录</h2>
              <small>{{ activeMaterial.fileName }}</small>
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
                  ><strong>第 {{ item.page }} 页</strong
                  ><small>{{
                    item.parsed ? "已解析正文" : "原文待提取"
                  }}</small></span
                >
                <Star
                  v-if="markedPages.includes(item)"
                  class="ep-icon"
                  aria-label="已标注"
                />
                <CircleCheck
                  v-else-if="visited[materialId]?.includes(item.page)"
                  class="ep-icon read-icon"
                  aria-label="已打开"
                />
              </button>
            </li>
          </ol>
        </nav>
        <article class="ep-card reader-pane">
          <div class="ep-card-head reader-toolbar">
            <span class="ep-row"
              ><Reading class="ep-icon" aria-hidden="true" /><strong>{{
                activeMaterial.fileName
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
              <a
                v-if="!mockEnabled"
                class="ep-button"
                :href="getMaterialPdfUrl(materialId)"
                target="_blank"
                rel="noopener"
                >原 PDF</a
              >
            </div>
          </div>
          <div
            ref="readerText"
            class="reader-paper"
            tabindex="0"
            aria-label="当前页正文"
          >
            <div class="reader-sheet">
              <div class="ep-card-head reader-sheet-meta">
                <span>{{ selected?.name }}</span
                ><span>PAGE {{ page.page }} / {{ pages.length }}</span>
              </div>
              <h2>
                {{ pagePoints[0]?.title ?? "第 " + page.page + " 页正文" }}
              </h2>
              <div class="ep-card-head">
                <span class="ep-muted reader-mark-hint">{{
                  selection
                    ? "已选中文本，可保存为本页重点"
                    : "可选取正文片段或标注整页"
                }}</span>
                <button
                  type="button"
                  :aria-pressed="marked && !selection"
                  @mousedown.prevent
                  @click="toggleMark"
                >
                  <Star class="ep-icon" aria-hidden="true" />{{
                    selection
                      ? "标注选中文本"
                      : marked
                        ? "已标注为重点"
                        : "标注为重点"
                  }}
                </button>
              </div>
              <div
                ref="content"
                class="reader-text"
                :style="{ fontSize: scale + '%' }"
                @pointerup="captureSelection"
                @keyup="captureSelection"
              >
                <template v-if="highlight"
                  >{{ highlight.before }}<mark>{{ highlight.excerpt }}</mark
                  >{{ highlight.after }}</template
                ><template v-else>{{
                  page.text || "本页暂无可提取文本。"
                }}</template>
              </div>
              <div v-if="pageIndex === pages.length - 1" class="reader-finish">
                <CircleCheck class="ep-icon" aria-hidden="true" />
                <div>
                  <strong>已到资料末页</strong
                  ><small>查看知识结构图与个人重点。</small>
                </div>
                <button
                  class="primary"
                  type="button"
                  @click="summaryVisible = true"
                >
                  查看学习总结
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
            <label
              >跳转到
              <select
                class="ep-control"
                :value="pageNumber"
                @change="
                  turnPage(Number(($event.target as HTMLSelectElement).value))
                "
              >
                <option
                  v-for="item in pages"
                  :key="item.page"
                  :value="item.page"
                >
                  第 {{ item.page }} 页
                </option>
              </select></label
            >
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
                id === "points" ? pagePoints.length : markedPages.length
              }}</span>
            </button>
          </div>
          <p class="ep-banner companion-context">
            {{
              tab === "points"
                ? `第 ${page.page} 页 · 关联知识点`
                : "当前资料 · 我的重点"
            }}
          </p>
          <template v-if="tab === 'points'">
            <p v-if="!pagePoints.length" class="ep-empty">
              本页暂无关联知识点。
            </p>
            <ul v-else class="ep-list">
              <li
                v-for="point in pagePoints"
                :key="point.id"
                class="ep-row-card"
              >
                <div class="eyebrow">{{ point.chapter }}</div>
                <h3>{{ point.title }}</h3>
                <p v-if="point.description">{{ point.description }}</p>
                <span class="ep-badge">{{
                  point.included ? "纳入复习" : "未纳入"
                }}</span>
              </li>
            </ul>
          </template>
          <template v-else>
            <p v-if="!markedPages.length" class="ep-empty">
              当前资料暂无重点标注。可从正文标注本页或保存选中文本。
            </p>
            <ul v-else class="ep-list">
              <li
                v-for="item in markedPages"
                :key="item.page"
                class="ep-row-card"
              >
                <button type="button" @click="openNote(item.page)">
                  <Star class="ep-icon" aria-hidden="true" />查看第
                  {{ item.page }} 页重点
                </button>
                <p v-if="item.text" class="reader-note-text">
                  {{ excerpts[materialId + ":" + item.page] || item.text }}
                </p>
              </li>
            </ul>
          </template>
          <button
            class="reader-summary-link"
            type="button"
            @click="summaryVisible = true"
          >
            <DataAnalysis class="ep-icon" aria-hidden="true" />查看学习回顾
          </button>
        </aside>
      </div>
    </template>
    <article v-else class="ep-card">
      <h2>{{ selected ? "当前课程暂无可阅读资料" : "先选择一门课程" }}</h2>
      <p class="ep-muted">
        {{
          selected
            ? "资料处理完成后，可以在这里阅读正文。"
            : "选择课程后可以打开其中已处理完成的资料。"
        }}
      </p>
      <RouterLink
        class="ep-button primary"
        :to="selected ? '/materials' : '/courses'"
        >{{ selected ? "查看课程资料" : "前往课程与考试" }}</RouterLink
      >
    </article>
  </section>
</template>

<style scoped>
.reader-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.reader-controls label {
  min-width: 125px;
  max-width: 245px;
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
  font-size: 12px;
}
.reader-mode-dot {
  width: 8px;
  height: 8px;
  margin-inline: 4px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 0 4px var(--soft);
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
  gap: 8px;
  white-space: nowrap;
}
.reader-grid {
  display: grid;
  grid-template-columns: minmax(136px, 220px) minmax(0, 1fr) minmax(
      258px,
      320px
    );
  gap: 12px;
  align-items: start;
}
.reader-grid.reader-expanded {
  grid-template-columns: minmax(136px, 220px) minmax(0, 1fr);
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
  padding: 15px 13px;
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
  gap: 4px;
}
.reader-outline button {
  width: 100%;
  justify-content: space-between;
  text-align: left;
  border-color: transparent;
  min-height: 43px;
}
.reader-outline button small {
  display: block;
  color: var(--muted);
  font-weight: 400;
}
.reader-outline button[aria-current="page"] {
  color: var(--accent);
  background: var(--soft);
  border-color: var(--soft-line);
}
.read-icon {
  color: var(--positive);
}
.reader-pane {
  overflow: hidden;
  padding: 0;
}
.reader-toolbar,
.reader-pagination {
  padding: 10px 13px;
}
.reader-toolbar {
  background: var(--surface-alt);
}
.reader-toolbar strong {
  overflow-wrap: anywhere;
}
.reader-paper {
  background: var(--surface-alt);
  border-block: 1px solid var(--line);
  padding: clamp(12px, 2.1vw, 26px);
}
.reader-paper:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.reader-toolbar button {
  min-height: 28px;
  padding: 0 9px;
  font-size: 12px;
}
.reader-sheet {
  max-width: 760px;
  margin: 0 auto;
  background: var(--surface-elevated);
  border: 1px solid var(--line);
  border-radius: 4px;
  min-height: 620px;
  padding: clamp(24px, 3.6vw, 48px) clamp(24px, 4vw, 56px);
  box-shadow: 0 4px 18px rgba(17, 29, 44, 0.05);
}
.reader-sheet-meta {
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.04em;
}
.reader-sheet h2 {
  margin-block: 22px 12px;
  font-size: clamp(20px, 1.8vw, 26px);
  letter-spacing: -0.02em;
  overflow-wrap: anywhere;
}
.reader-text {
  margin: 18px 0;
  line-height: 1.92;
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
.reader-mark-hint {
  font-size: 11px;
}
.reader-finish {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 8px;
  margin-top: 20px;
  padding-top: 15px;
  border-top: 1px solid var(--line);
}
.reader-finish small {
  display: block;
  color: var(--muted);
}
.reader-companion {
  padding: 11px;
}
.reader-companion .ep-tabs button {
  flex: 1;
  font-size: 12px;
}
.reader-companion .ep-tabs .ep-badge {
  padding-inline: 4px;
}
.companion-context {
  font-size: 12px;
}
.reader-companion .reader-summary-link {
  margin-top: 12px;
}
.reader-note-text {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.reader-summary-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(300px, 0.75fr);
  gap: 16px;
  align-items: stretch;
}
.reader-summary-grid .ep-card {
  margin: 0;
}
.summary-map {
  background: radial-gradient(
    circle at 50% 42%,
    color-mix(in srgb, var(--accent) 8%, var(--surface)),
    var(--surface) 64%
  );
}
.map-root {
  width: fit-content;
  min-width: 190px;
  max-width: 100%;
  margin: 28px auto 0;
  padding: 13px 20px;
  border: 1px solid var(--accent);
  border-radius: 8px;
  background: var(--soft);
  color: var(--accent);
  font-weight: 700;
  text-align: center;
  box-shadow: 0 5px 16px rgba(24, 39, 54, 0.05);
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
  gap: 8px;
  background: var(--surface);
  box-shadow: 0 5px 16px rgba(24, 39, 54, 0.04);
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
    grid-template-columns: 135px minmax(0, 1fr) 245px;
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
</style>
