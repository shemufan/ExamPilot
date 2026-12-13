<script setup lang="ts">
import { computed } from "vue";
import { buildHighlightSegments } from "./textHighlight";

const props = defineProps<{
  text: string;
  query?: string;
  phrases?: readonly string[];
}>();

const isVerifiedMode = computed(() => props.phrases !== undefined);

const segments = computed(() =>
  buildHighlightSegments(props.text, {
    query: props.query,
    phrases: props.phrases,
  }),
);
</script>

<template>
  <span>
    <template v-for="(segment, index) in segments" :key="index">
      <mark
        v-if="segment.match"
        :class="isVerifiedMode ? 'verified-highlight' : 'literal-query-match'"
        >{{ segment.text }}</mark
      >
      <span v-else-if="segment.relevantSentence" class="relevant-sentence">{{
        segment.text
      }}</span>
      <template v-else>{{ segment.text }}</template>
    </template>
  </span>
</template>

<style scoped>
.relevant-sentence {
  background: color-mix(in srgb, var(--warning) 10%, var(--surface));
  border-radius: 2px;
  box-decoration-break: clone;
}
.literal-query-match {
  padding: 0 2px;
  border-radius: 3px;
  color: var(--ink);
  font-weight: 600;
  background: color-mix(in srgb, var(--warning) 28%, var(--surface));
  border-bottom: 1.5px solid color-mix(in srgb, var(--warning) 65%, transparent);
  box-decoration-break: clone;
}
.verified-highlight {
  padding: 0 3px;
  border-radius: 3px;
  color: var(--ink);
  background: color-mix(in srgb, var(--teal) 20%, var(--surface));
  border-bottom: 1.5px solid color-mix(in srgb, var(--teal) 55%, transparent);
  font-weight: 600;
  box-decoration-break: clone;
}
</style>
