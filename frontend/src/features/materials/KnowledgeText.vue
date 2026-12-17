<script setup lang="ts">
import { computed } from "vue";
import "katex/dist/katex.min.css";
import { renderDescription } from "./description";
const props = defineProps<{ text: string }>();
const content = computed(() => renderDescription(props.text));
</script>
<template>
  <!-- Only the restricted Markdown renderer and KaTeX produce HTML here. -->
  <!-- eslint-disable-next-line vue/no-v-html -->
  <div class="knowledge-text" v-html="content" />
</template>
<style scoped>
.knowledge-text {
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
.knowledge-text :deep(:is(p, pre, blockquote, ul, ol, h1, h2, h3, h4, h5, h6)) {
  margin: 0.36em 0;
}
.knowledge-text :deep(:is(h1, h2, h3, h4, h5, h6)) {
  font-size: 1em;
  color: var(--ink);
}
.knowledge-text :deep(:is(ul, ol)) {
  padding-left: 1.4em;
}
.knowledge-text :deep(strong) {
  color: var(--ink);
  font-weight: 650;
}
.knowledge-text :deep(li) {
  display: list-item;
  margin-block: 0.22em;
}
.knowledge-text :deep(li::marker) {
  color: var(--accent);
}
.knowledge-text :deep(ul) {
  list-style: disc;
}
.knowledge-text :deep(ol) {
  list-style: decimal;
}
.knowledge-text :deep(pre) {
  white-space: pre-wrap;
  background: var(--surface-alt);
  padding: 8px;
}
.knowledge-text :deep(.katex) {
  font-size: 1.08em;
  white-space: nowrap;
  overflow-wrap: normal;
}
.knowledge-text :deep(.katex-display) {
  overflow-x: auto;
  overflow-y: hidden;
  margin: 0.45em 0;
  padding-block: 4px;
}
.knowledge-text :deep(blockquote) {
  padding-inline: 0.7em;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
}
</style>
