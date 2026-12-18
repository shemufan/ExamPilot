<script setup lang="ts">
import { ref, computed, watch } from "vue";
import type { components } from "../../types/api.generated";
import { listKnowledge } from "../materials/data";
import TaskDirectory from "../learning/TaskDirectory.vue";
import { buildTaskScope } from "../learning/taskScope";
const props = defineProps<{
  task: components["schemas"]["StudyTask"];
  plan: string;
}>();
const points = ref<components["schemas"]["KnowledgePoint"][]>([]);
const state = ref<"loading" | "ready" | "failed">("loading");
const retry = ref(0);
watch(
  [() => props.task.courseId, retry],
  async ([id], _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    points.value = [];
    state.value = "loading";
    try {
      const result = await listKnowledge(id);
      if (active) {
        points.value = result;
        state.value = "ready";
      }
    } catch {
      if (active) state.value = "failed";
    }
  },
  { immediate: true },
);
const scope = computed(() => buildTaskScope(props.task, points.value));
</script>
<template>
  <p v-if="state === 'loading'" role="status">正在整理本次复习资料…</p>
  <div v-else>
    <p v-if="state === 'failed'" class="ep-error" role="alert">
      无法加载知识点，可按页查看资料。 <button @click="retry++">重试</button>
    </p>
    <TaskDirectory :task="task" :plan="plan" :scope="scope" />
  </div>
</template>
