<script setup lang="ts">
import { computed } from "vue";
import { Clock, ArrowDown } from "@element-plus/icons-vue";
import { timeOptions, type Step } from "./timeOptions";
const props = defineProps<{ step: Step; end?: boolean; label: string }>();
const value = defineModel<string>({ required: true });
const options = computed(() =>
  timeOptions(props.step, !!props.end, value.value),
);
</script>
<template>
  <span class="time-choice"
    ><Clock class="ep-icon" aria-hidden="true" /><select
      v-model="value"
      required
      :aria-label="label"
      class="ep-control"
    >
      <option v-if="!options.includes(value)" value="" disabled>请选择</option>
      <option v-for="option in options" :key="option" :value="option">
        {{ option }}
      </option></select
    ><ArrowDown class="ep-icon" aria-hidden="true"
  /></span>
</template>
<style scoped>
.time-choice {
  display: block;
  position: relative;
  min-width: 0;
}
.time-choice select {
  width: 100%;
  appearance: none;
  cursor: pointer;
  padding-inline: 32px 22px;
  font-variant-numeric: tabular-nums;
}
.time-choice svg {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  pointer-events: none;
  color: var(--muted);
  width: 15px;
  left: 10px;
}
.time-choice svg:last-child {
  left: auto;
  right: 9px;
  width: 12px;
}
</style>
