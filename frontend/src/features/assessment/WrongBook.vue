<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { components } from "../../types/api.generated";
import { getAssessment, getAssessmentResult } from "./api";
import KnowledgeText from "../materials/KnowledgeText.vue";
import AppSelect from "../../components/AppSelect.vue";

type S = components["schemas"];
const props = defineProps<{
  records: S["AssessmentSummary"][];
  titles: Record<string, string>;
  eligible: string[];
  course: string;
  disabled: boolean;
}>();
defineEmits<{ retest: [ids: string[]] }>();

const open = ref(false);
const loading = ref(false);
const failed = ref(0);
const query = ref("");
const filter = ref("all");
const attempt = ref(0);
const history = ref<
  { paper: S["Assessment"]; result: S["AssessmentResult"] }[]
>([]);
const filterOptions = [
  { value: "all", label: "全部错题" },
  { value: "pending", label: "知识点未复测" },
  { value: "done", label: "知识点已复测" },
];

watch([open, () => props.records, attempt], async ([enabled], _, onCleanup) => {
  let live = true;
  onCleanup(() => {
    live = false;
  });
  if (!enabled) return;
  history.value = [];
  failed.value = 0;
  loading.value = true;
  const records = props.records.filter((r) => r.submissionId);
  for (let i = 0; i < records.length && live; i += 3) {
    const page = await Promise.allSettled(
      records.slice(i, i + 3).map(async (r) => {
        const [paper, result] = await Promise.all([
          getAssessment(r.id),
          getAssessmentResult(r.id),
        ]);
        return { paper, result };
      }),
    );
    if (!live) return;
    for (const item of page) {
      if (item.status === "fulfilled") history.value.push(item.value);
      else failed.value++;
    }
  }
  if (live) loading.value = false;
});

const wrong = computed(() => {
  const seen = new Set<string>();
  return [...history.value]
    .sort(
      (a, b) =>
        Date.parse(b.result.submittedAt) - Date.parse(a.result.submittedAt),
    )
    .flatMap(({ paper, result }) => {
      const items = result.questionResults
        .filter((q) => q.isCorrect === false)
        .map((q) => ({
          q,
          stem:
            paper.questions.find((item) => item.id === q.questionId)?.stem ??
            "",
          retested: seen.has(q.knowledgePointId),
          at: result.submittedAt,
        }));
      if (paper.kind === "retest") {
        for (const q of result.questionResults) {
          if (q.isCorrect !== null) seen.add(q.knowledgePointId);
        }
      }
      return items;
    })
    .filter(
      ({ q, stem, retested }) =>
        (filter.value === "all" || retested === (filter.value === "done")) &&
        [props.titles[q.knowledgePointId], stem]
          .join(" ")
          .toLowerCase()
          .includes(query.value.trim().toLowerCase()),
    );
});

const scope = computed(() => [
  ...new Set(
    wrong.value
      .map((x) => x.q.knowledgePointId)
      .filter((id) => props.eligible.includes(id)),
  ),
]);
</script>

<template>
  <details
    class="ep-card wrong-book"
    @toggle="open = ($event.target as HTMLDetailsElement).open"
  >
    <summary>本课程错题回顾与复测</summary>
    <div class="ep-actions">
      <input
        v-model="query"
        type="search"
        class="ep-control"
        placeholder="搜索知识点或题干"
        aria-label="搜索错题"
      />
      <AppSelect
        v-model="filter"
        class="wrong-filter"
        aria-label="复测进度"
        :options="filterOptions"
      />
      <button
        type="button"
        :disabled="disabled || loading || !scope.length || scope.length > 20"
        @click="$emit('retest', scope)"
      >
        复测筛选范围（{{ scope.length }} 个知识点）
      </button>
    </div>
    <p v-if="scope.length > 20">请缩小范围至 20 个知识点以内。</p>
    <p v-if="loading" role="status">正在整理已交卷的题目…</p>
    <p v-if="failed" role="alert">
      {{ failed }} 份历史测评未能读取，复测状态可能不完整。
      <button type="button" @click="attempt++">重试</button>
    </p>
    <p v-if="!wrong.length && !loading" class="ep-muted">当前范围没有错题。</p>
    <div class="ep-fields wrong-list">
      <article
        v-for="{ q, stem, retested, at } in wrong"
        :key="q.questionId"
        class="ep-row-card ep-fields"
      >
        <strong>
          {{ titles[q.knowledgePointId] ?? "原知识点已移除" }} ·
          {{ retested ? "已复测" : "未复测" }} ·
          {{ new Date(at).toLocaleDateString() }}
        </strong>
        <KnowledgeText :text="stem" />
        <small>
          你的选择 {{ q.selectedOptionId }} · 正确答案 {{ q.correctOptionId }}
        </small>
        <details>
          <summary>查看解析与出处</summary>
          <KnowledgeText :text="q.explanation" />
          <div class="ep-actions">
            <RouterLink
              v-for="src in q.sources.filter((s) => s.valid)"
              :key="src.chunkId"
              class="ep-button ep-btn-sm"
              :to="{
                path: '/learning',
                query: {
                  course,
                  material: src.materialId,
                  page: src.page,
                  chunk: src.chunkId,
                },
              }"
            >
              {{ src.fileName }} · P{{ src.page }}
            </RouterLink>
          </div>
        </details>
        <button
          v-if="eligible.includes(q.knowledgePointId)"
          type="button"
          class="ep-btn-sm tone-teal"
          :disabled="disabled"
          @click="$emit('retest', [q.knowledgePointId])"
        >
          复测这个知识点
        </button>
        <small v-else class="ep-muted">当前缺少有效出题来源。</small>
      </article>
    </div>
  </details>
</template>

<style scoped>
.wrong-book {
  margin-block: 14px;
}
.wrong-book summary {
  cursor: pointer;
  font-weight: 600;
}
.wrong-book .ep-actions {
  margin-block: 12px;
}
.wrong-book .ep-control,
.wrong-filter {
  max-width: 230px;
}
.wrong-list {
  max-height: 52vh;
  overflow: auto;
}
.wrong-list button {
  justify-self: start;
}
</style>
