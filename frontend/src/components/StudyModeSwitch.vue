<script setup lang="ts">
import { Aim, Lightning, Timer } from "@element-plus/icons-vue";
import {
  activeMode,
  studyModes,
  usePreferences,
} from "../workspace/preferences";
defineProps<{ label: string }>();
const { update } = usePreferences();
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
  </div>
</template>
