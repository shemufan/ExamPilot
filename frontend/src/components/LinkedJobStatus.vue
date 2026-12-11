<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { mockEnabled } from "../api";
import { getJob } from "../features/materials/data";
import type { components } from "../types/api.generated";
import {
  describeJob,
  jobDestinations,
  jobResultRoute,
} from "../workspace/jobPresentation";

const route = useRoute();
const job = ref<components["schemas"]["Job"] | null>(null);
const error = ref("");
const retry = ref(0);
const requestedJob = computed(() =>
  !mockEnabled && !route.query.answer && typeof route.query.job === "string"
    ? route.query.job
    : "",
);
const result = computed(() =>
  job.value ? jobResultRoute(job.value) : undefined,
);

watch(
  [requestedJob, retry, () => route.path],
  async ([id, , path], _, onCleanup) => {
    job.value = null;
    error.value = "";
    if (!id) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    onCleanup(() => {
      active = false;
      clearTimeout(timer);
    });
    async function poll() {
      try {
        const current = await getJob(id);
        if (!active) return;
        if (jobDestinations[current.kind].path !== path) {
          error.value = "此任务与当前页面不匹配。请从任务动态重新打开。";
          return;
        }
        job.value = current;
        if (current.status === "pending" || current.status === "running")
          timer = setTimeout(() => void poll(), 2000);
      } catch {
        if (active) error.value = "暂时无法读取任务进度。";
      }
    }
    await poll();
  },
  { immediate: true },
);
</script>

<template>
  <section
    v-if="requestedJob"
    class="ep-banner ep-card-head"
    aria-label="任务进度"
  >
    <div v-if="job">
      <strong>{{ jobDestinations[job.kind].label }}</strong>
      <p role="status">{{ describeJob(job) }}</p>
      <p v-if="job.error" class="ep-muted">{{ job.error.message }}</p>
    </div>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else role="status">正在读取任务进度…</p>
    <RouterLink v-if="result" class="ep-button primary" :to="result"
      >查看结果</RouterLink
    >
    <button v-else-if="error" type="button" @click="retry++">重试</button>
  </section>
</template>
