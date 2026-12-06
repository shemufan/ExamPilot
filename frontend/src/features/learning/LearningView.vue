<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { mockEnabled } from "../../api";
import { listKnowledge, listMaterials, listPages } from "../materials/data";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
const route = useRoute();
const { selected, refresh, error: coursesError } = useCourses();
const pages = ref<Schema["MaterialPage"][]>([]);
const points = ref<Schema["KnowledgePoint"][]>([]);
const materialId = ref("");
const pageNumber = ref(1);
const tab = ref<"points" | "notes" | "summary">("points");
const notes = ref<string[]>([]);
const scale = ref(1);
const loading = ref(false);
const error = ref("");
const page = computed(() =>
  pages.value.find((item) => item.page === pageNumber.value),
);
const pagePoints = computed(() =>
  points.value.filter((item) =>
    item.sources.some(
      (source) =>
        source.materialId === materialId.value &&
        source.page === pageNumber.value &&
        source.valid,
    ),
  ),
);
const noteKey = computed(() => materialId.value + ":" + pageNumber.value);
const marked = computed(() => notes.value.includes(noteKey.value));
onMounted(() => {
  void refresh();
  try {
    notes.value = JSON.parse(sessionStorage.getItem("ep-study-marks") ?? "[]");
  } catch {
    /* use empty marks */
  }
});
watch(
  [() => selected.value?.id, () => route.fullPath],
  async ([id], _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    if (!id) return;
    loading.value = true;
    pages.value = [];
    points.value = [];
    error.value = "";
    tab.value = route.query.mode === "fragment" ? "notes" : "points";
    try {
      const materials = (await listMaterials(id)).filter(
        (item) => item.status === "ready",
      );
      const target =
        materials.find((item) => item.id === route.query.material) ??
        (route.query.material ? undefined : materials[0]);
      if (!active) return;
      if (!target) {
        if (route.query.material) {
          error.value =
            "当前课程中未找到所请求的资料，请检查当前课程或返回资料页重新打开。";
        }
        return;
      }
      const [nextPages, nextPoints] = await Promise.all([
        listPages(target.id, target.pageCount),
        listKnowledge(id),
      ]);
      if (!active) return;
      materialId.value = target.id;
      pages.value = nextPages;
      points.value = nextPoints;
      const requested = route.query.page
        ? Number(route.query.page)
        : mockEnabled && route.query.mode === "sprint"
          ? 2
          : 1;
      pageNumber.value = nextPages.some((item) => item.page === requested)
        ? requested
        : (nextPages[0]?.page ?? 1);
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
  notes.value = marked.value
    ? notes.value.filter((note) => note !== id)
    : [...notes.value, id];
  try {
    sessionStorage.setItem("ep-study-marks", JSON.stringify(notes.value));
  } catch {
    /* in-memory state remains available */
  }
}
</script>

<template>
  <section aria-labelledby="reader-title">
    <h1 id="reader-title">在线学习</h1>
    <p class="intro">
      {{ selected?.name ?? "请先选择课程" }} · 阅读正文、对应知识点与个人标注。
    </p>
    <p v-if="loading" role="status">正在加载正文…</p>
    <p v-else-if="error || coursesError" class="ep-error" role="alert">
      {{ error || coursesError }}
    </p>
    <div v-else-if="page" class="ep-grid">
      <article class="ep-card">
        <div class="ep-actions">
          <label
            >页码
            <select v-model.number="pageNumber" class="ep-control">
              <option v-for="item in pages" :key="item.page" :value="item.page">
                第 {{ item.page }} 页
              </option>
            </select></label
          >
          <button
            type="button"
            aria-label="减小字号"
            @click="scale = Math.max(0.9, scale - 0.1)"
          >
            A−
          </button>
          <button
            type="button"
            aria-label="增大字号"
            @click="scale = Math.min(1.4, scale + 0.1)"
          >
            A+
          </button>
        </div>
        <pre :style="{ fontSize: scale + 'rem' }">{{
          page.text ?? "本页暂无可提取文本。"
        }}</pre>
        <button type="button" :aria-pressed="marked" @click="toggleMark">
          {{ marked ? "已标注为重点" : "标注为重点" }}
        </button>
      </article>
      <aside class="ep-card">
        <div class="ep-actions">
          <button
            type="button"
            :aria-pressed="tab === 'points'"
            @click="tab = 'points'"
          >
            知识点
          </button>
          <button
            type="button"
            :aria-pressed="tab === 'notes'"
            @click="tab = 'notes'"
          >
            我的重点
          </button>
          <button
            type="button"
            :aria-pressed="tab === 'summary'"
            @click="tab = 'summary'"
          >
            学习回顾
          </button>
        </div>
        <template v-if="tab === 'points'">
          <p v-if="!pagePoints.length">本页暂无关联知识点。</p>
          <ul v-else class="ep-list">
            <li v-for="point in pagePoints" :key="point.id">
              {{ point.title }}
            </li>
          </ul>
        </template>
        <template v-else-if="tab === 'notes'">
          <p
            v-if="
              !pages.some((item) =>
                notes.includes(materialId + ':' + item.page),
              )
            "
          >
            本资料暂无标注。
          </p>
          <ul class="ep-list">
            <li
              v-for="item in pages.filter((item) =>
                notes.includes(materialId + ':' + item.page),
              )"
              :key="item.page"
            >
              <button type="button" @click="pageNumber = item.page">
                查看第 {{ item.page }} 页重点
              </button>
            </li>
          </ul>
        </template>
        <template v-else>
          <p>
            本资料共 {{ pages.length }} 页，已标注
            {{
              pages.filter((item) =>
                notes.includes(materialId + ":" + item.page),
              ).length
            }}
            页。
          </p>
          <ol>
            <li v-for="point in points" :key="point.id">{{ point.title }}</li>
          </ol>
        </template>
      </aside>
    </div>
    <RouterLink v-else to="/materials">返回课程资料</RouterLink>
  </section>
</template>
