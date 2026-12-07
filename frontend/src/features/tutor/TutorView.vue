<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
import { listMaterials, listPages } from "../materials/data";
import { findEvidenceMatch } from "./search";

const { courses, selected, select, refresh } = useCourses();
const query = ref("");
const reply = ref<{
  text: string;
  materialId?: string;
  fileName?: string;
  page?: number;
} | null>(null);
const busy = ref(false);
let generation = 0;
onMounted(refresh);
watch(
  () => selected.value?.id,
  () => {
    generation++;
    busy.value = false;
    query.value = "";
    reply.value = null;
  },
  { flush: "sync" },
);
onUnmounted(() => {
  generation++;
});

async function ask() {
  const courseId = selected.value?.id;
  const text = query.value.trim().toLowerCase();
  if (!mockEnabled || !courseId || !text || busy.value) return;
  const token = ++generation;
  busy.value = true;
  reply.value = null;
  try {
    const materials = await listMaterials(courseId);
    const all = await Promise.all(
      materials
        .filter((item) => item.status === "ready")
        .map(async (item) => ({
          item,
          pages: await listPages(item.id, item.pageCount),
        })),
    );
    if (token !== generation) return;
    const hit = findEvidenceMatch(all, text);
    reply.value = hit
      ? {
          text: hit.page.text ?? "",
          materialId: hit.item.id,
          fileName: hit.item.fileName,
          page: hit.page.page,
        }
      : {
          text: "当前示例资料未找到足够依据。可改用资料中出现的术语，例如“信号量”或“滑动窗口”。",
        };
  } catch {
    if (token === generation)
      reply.value = { text: "资料暂不可读取，可以重试。" };
  } finally {
    if (token === generation) busy.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="tutor-title">
    <h1 id="tutor-title">资料问答</h1>
    <p class="intro">
      {{
        mockEnabled
          ? "在当前示例资料库按词查找原文，也可跳转核对页码。"
          : "正式问答需课程证据检索和模型授权，等待业务服务接通。"
      }}
    </p>
    <article v-if="mockEnabled" class="ep-card">
      <form class="ep-fields" @submit.prevent="ask">
        <label
          >资料库<select
            :value="selected?.id"
            @change="select(($event.target as HTMLSelectElement).value)"
          >
            <option
              v-for="course in courses"
              :key="course.id"
              :value="course.id"
            >
              {{ course.name }}
            </option>
          </select></label
        >
        <label
          >问题或检索词<input v-model="query" placeholder="例如：信号量"
        /></label>
        <button
          type="submit"
          class="primary"
          :disabled="busy || !selected || !query.trim()"
        >
          查找依据
        </button>
      </form>
      <p v-if="busy" role="status">正在查找资料…</p>
      <div v-if="reply" aria-live="polite">
        <p>{{ reply.text }}</p>
        <RouterLink
          v-if="reply.materialId"
          :to="{
            path: '/learning',
            query: { material: reply.materialId, page: reply.page },
          }"
          >{{ reply.fileName }} · P.{{ reply.page }}</RouterLink
        >
      </div>
    </article>
    <RouterLink v-else class="ep-button" to="/materials"
      >查看课程资料</RouterLink
    >
  </section>
</template>
