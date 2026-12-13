<script setup lang="ts">
import { Aim, Lightning, Timer } from "@element-plus/icons-vue";
import {
  activeMode,
  retryPreferences,
  studyModes,
  usePreferences,
} from "../workspace/preferences";
defineProps<{ label: string }>();
const { update, saving, syncError, pendingSync } = usePreferences();
const icons = { focus: Aim, fragment: Lightning, sprint: Timer };
</script>
<template>
  <div class="ep-mode" role="group" :aria-label="label">
    <button
      v-for="(mode, id) in studyModes"
      :key="id"
      type="button"
      :aria-pressed="activeMode === id"
      @click="update({ mode: id })"
    >
      <component :is="icons[id]" class="ep-icon" aria-hidden="true" />{{
        mode.label
      }}
    </button>
    <span v-if="saving" class="ep-mode-feedback" role="status">同步中</span>
    <button
      v-else-if="pendingSync && syncError"
      type="button"
      class="ep-mode-feedback"
      aria-label="偏好尚未同步，重试"
      @click="retryPreferences"
    >
      重试同步
    </button>
  </div>
</template>

<style scoped>
.ep-mode-feedback {
  color: var(--muted);
  font-size: var(--text-caption);
  white-space: nowrap;
}
</style>
