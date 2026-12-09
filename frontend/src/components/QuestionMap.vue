<script setup lang="ts">
import { Aim, InfoFilled } from "@element-plus/icons-vue";
import { computed } from "vue";
const props = defineProps<{
  questions: { id: string }[];
  answers: Record<string, string | number>;
  prefix: string;
}>();
const answered = computed(
  () =>
    props.questions.filter((item) => props.answers[item.id] !== undefined)
      .length,
);
function jump(id: string) {
  const row = document.getElementById(props.prefix + id);
  row?.scrollIntoView({ block: "start" });
  (
    row?.querySelector<HTMLInputElement>("input:checked") ??
    row?.querySelector("input")
  )?.focus({ preventScroll: true });
}
</script>
<template>
  <aside class="ep-card answer-map">
    <div class="ep-kicker">PROGRESS</div>
    <h2 class="ep-row"><Aim class="ep-icon" aria-hidden="true" />答题进度</h2>
    <div class="answer-map-items">
      <button
        v-for="(item, index) in questions"
        :key="item.id"
        type="button"
        :data-answered="answers[item.id] !== undefined"
        :aria-label="
          '第 ' +
          (index + 1) +
          ' 题，' +
          (answers[item.id] !== undefined ? '已作答' : '未作答')
        "
        @click="jump(item.id)"
      >
        {{ index + 1 }}
      </button>
    </div>
    <p class="ep-muted" aria-live="polite">
      已作答 {{ answered }} / {{ questions.length }}
    </p>
    <progress
      class="ep-meter"
      aria-label="已作答题目"
      :value="answered"
      :max="questions.length"
    />
    <p class="ep-banner ep-row">
      <InfoFilled class="ep-icon" aria-hidden="true" />答完所有题目即可提交。
    </p>
  </aside>
</template>
<style scoped>
.answer-map {
  position: sticky;
  top: 80px;
  align-self: start;
}
.answer-map-items {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
  margin-top: 12px;
}
.answer-map-items button {
  min-width: 0;
  aspect-ratio: 1;
  padding: 0;
  border-radius: 8px;
  background: var(--surface-alt);
  border-color: transparent;
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
}
.answer-map-items button[data-answered="true"] {
  color: #ffffff;
  background: var(--accent-fill);
  border-color: transparent;
}
.answer-map .ep-banner {
  font-size: 12px;
}
@media (max-width: 925px) {
  .answer-map {
    position: static;
  }
}
</style>
