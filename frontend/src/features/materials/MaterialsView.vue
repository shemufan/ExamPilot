<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
import type { components } from "../../types/api.generated";
import { getJob, listKnowledge, listMaterials, uploadDocuments } from "./data";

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
const error = ref("");
const loading = ref(false);
const reload = ref(0);
const files = ref<File[]>([]);
const uploadKey = ref("");
const uploading = ref(false);
const uploadError = ref("");
const fileInput = ref<HTMLInputElement | null>(null);
watch(
  () => selected.value?.id,
  () => {
    files.value = [];
    uploadKey.value = "";
    activeJobIds.value = [];
    activeJobs.value = [];
    jobNotice.value = "";
    uploadError.value = "";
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
      uploadError.value = cause instanceof Error ? cause.message : "上传失败。";
  } finally {
    uploading.value = false;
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
      if (active)
        error.value = cause instanceof Error ? cause.message : "资料暂不可用。";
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
          jobNotice.value = `任务 ${failed.stage} 阶段${failed.status === "failed" ? "失败" : "已取消"}：${failed.error.message}`;
        }
        if (activeJobs.value.length < results.length) {
          reload.value++;
        }
        if (activeJobs.value.length > 0) {
          timer = setTimeout(tick, 2000);
        }
      } catch (cause) {
        if (active)
          error.value =
            cause instanceof Error ? cause.message : "暂时无法恢复任务状态。";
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
    <p v-for="item in activeJobs" :key="item.jobId" role="status">
      任务状态 · {{ item.status }}（{{ item.stage }}）
    </p>
    <p v-if="jobNotice" class="ep-error" role="alert">{{ jobNotice }}</p>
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
            <RouterLink
              v-if="item.status === 'ready'"
              :to="{ path: '/learning', query: { material: item.id } }"
              >打开正文</RouterLink
            >
          </li>
        </ul>
      </article>
      <article class="ep-card">
        <h2>知识结构</h2>
        <p v-if="!points.length && !loading">暂无知识点。</p>
        <ul class="ep-list">
          <li v-for="point in points" :key="point.id">
            <strong>{{ point.title }}</strong>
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
      </article>
    </div>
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
