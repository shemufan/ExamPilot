<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import type { components } from "../../types/api.generated";
import { activeTopic, studyLocation, type TaskScope } from "./taskScope";
const props = defineProps<{
  task: components["schemas"]["StudyTask"];
  plan: string;
  scope: TaskScope;
  material?: string;
  page?: number;
}>();
const route = useRoute();
const current = computed(() =>
  activeTopic(
    props.scope,
    props.material ?? "",
    props.page ?? 0,
    route.query.point,
    route.query.chunk,
  ),
);
const index = computed(() =>
  props.scope.steps.findIndex((t) => t.id === current.value?.id),
);
const list = ref<HTMLElement>();
watch(
  [list, index, () => props.material, () => props.page],
  () => {
    const node = list.value?.querySelector<HTMLElement>(
      '[aria-current="step"]',
    );
    if (node && list.value)
      list.value.scrollTop = node.offsetTop - list.value.clientHeight / 2;
  },
  { flush: "post", immediate: true },
);
const start = computed(() => {
  const first = props.scope.steps[0];
  const page = first?.pages[0] ?? props.scope.pages[0];
  return page && studyLocation(props.task, props.plan, page, first?.id);
});
</script>
<template>
  <div class="scope" :class="{ compact: material }">
    <div class="directory">
      <header>
        <strong>本次复习清单</strong
        ><small v-if="material">{{
          index < 0
            ? "当前页不在清单中"
            : "当前 " + (index + 1) + " / " + scope.steps.length
        }}</small
        ><small v-else>{{ scope.count }} 个知识点</small>
      </header>
      <div class="entries" ref="list">
        <section v-for="file in scope.groups" :key="file.id">
          <div class="file">
            <span>PDF</span><b>{{ file.name }}</b
            ><small>{{ file.pages.length }} 页</small>
          </div>
          <div
            v-for="topic in file.topics"
            :key="topic.id"
            class="topic"
            :aria-current="
              material === file.id && current?.id === topic.id
                ? 'step'
                : undefined
            "
          >
            <span class="number">{{
              String(
                scope.steps.findIndex((t) => t.id === topic.id) + 1,
              ).padStart(2, "0")
            }}</span>
            <RouterLink
              v-if="studyLocation(task, plan, topic.pages[0], topic.id)"
              class="name"
              :to="studyLocation(task, plan, topic.pages[0], topic.id)!"
              >{{ topic.title }}</RouterLink
            >
            <span v-else class="name">{{ topic.title }}</span>
            <div class="chips">
              <template v-for="ref in topic.pages" :key="ref.page">
                <RouterLink
                  v-if="studyLocation(task, plan, ref, topic.id)"
                  :to="studyLocation(task, plan, ref, topic.id)!"
                  :aria-label="
                    topic.title + ' · ' + file.name + ' 第 ' + ref.page + ' 页'
                  "
                  :aria-current="
                    material === file.id &&
                    page === ref.page &&
                    current?.id === topic.id
                      ? 'page'
                      : undefined
                  "
                  >第 {{ ref.page }} 页</RouterLink
                >
                <small v-else>第 {{ ref.page }} 页</small>
              </template>
            </div>
          </div>
          <div class="chips file-pages" v-if="material && scope.unmatched">
            全部页码
            <RouterLink
              v-for="ref in file.pages"
              :key="ref.page"
              :to="studyLocation(task, plan, ref)!"
              >{{ ref.page }}</RouterLink
            >
          </div>
        </section>
        <div v-for="item in scope.missing" :key="item.id" class="topic">
          <span class="name">{{ item.title }}</span
          ><small>{{ item.reason }}</small>
        </div>
        <div v-for="ref in scope.invalid" :key="ref.chunkId" class="topic">
          <small>{{ ref.fileName }} · 第 {{ ref.page }} 页（已失效）</small>
        </div>
      </div>
    </div>
    <div v-if="!material" class="overview">
      <div class="stats">
        <span>计划时长</span
        ><strong>{{ task.estimatedMinutes }} <small>分钟</small></strong>
        <div>
          {{ scope.count }} 个知识点 · {{ scope.groups.length }} 份资料 ·
          {{ scope.pages.length }} 页
        </div>
      </div>
      <div class="map">
        <b>按页跳转</b>
        <div v-for="file in scope.groups" :key="file.id">
          <p>{{ file.name }}</p>
          <div class="chips">
            <template v-for="ref in file.pages" :key="ref.page">
              <RouterLink
                v-if="studyLocation(task, plan, ref)"
                :to="studyLocation(task, plan, ref)!"
                :aria-label="file.name + ' 第 ' + ref.page + ' 页'"
                >{{ ref.page }}</RouterLink
              >
              <span v-else>{{ ref.page }}</span></template
            >
          </div>
        </div>
        <small v-if="!scope.pages.length">当前任务没有可打开的资料。</small>
      </div>
      <RouterLink v-if="start" :to="start" class="ep-button primary"
        >开始复习 →</RouterLink
      >
    </div>
  </div>
</template>
<style scoped>
.scope {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 18px;
  align-items: start;
  min-width: 0;
}
.directory,
.map,
.stats {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface);
  min-width: 0;
  overflow-wrap: anywhere;
}
.entries {
  position: relative;
  overflow: auto;
  max-height: 49dvh;
  scrollbar-width: thin;
  overscroll-behavior: contain;
}
header,
.topic,
.file,
.chips {
  display: flex;
  align-items: center;
  gap: 10px;
}
header,
.topic,
.file {
  padding: 12px 16px;
}
header,
.topic {
  justify-content: space-between;
}
.topic {
  border-top: 1px solid var(--line-soft);
  flex-wrap: wrap;
  font-size: 14px;
}
.file {
  background: var(--surface-alt);
  font-size: 14px;
}
.file span {
  background: var(--danger-soft);
  color: var(--danger);
  padding: 4px;
  font: bold 11px Arial;
  border-radius: 4px;
}
small,
.number {
  font-size: 13px;
  color: var(--muted);
}
.file small {
  margin-left: auto;
  white-space: nowrap;
}
.name {
  flex: 1;
  min-width: 84px;
  color: var(--ink);
  text-decoration: none;
}
a.name:hover {
  color: var(--accent);
  text-decoration: underline;
}
.chips {
  flex-wrap: wrap;
  gap: 6px;
}
.chips a,
.chips span {
  background: var(--soft);
  color: var(--accent);
  border-radius: 6px;
  padding: 6px 9px;
  font-size: 13px;
  text-decoration: none;
}
.chips a:hover,
.chips a[aria-current] {
  background: var(--accent-fill);
  color: white;
}
.overview,
.map,
.stats {
  display: grid;
  gap: 14px;
}
.map,
.stats {
  padding: 18px;
  font-size: 14px;
}
.map p {
  margin: 0 0 8px;
  font-size: 14px;
}
.stats {
  background: linear-gradient(125deg, #173d9e, #3165dc);
  color: white;
}
.stats strong {
  font-size: 34px;
  color: white;
}
.stats small {
  color: white;
}
.compact {
  display: block;
}
.compact .entries {
  max-height: calc(100dvh - 205px);
}
.compact .topic,
.compact .file,
.compact header,
.file-pages {
  padding: 10px;
  gap: 7px;
}
.compact .topic[aria-current] {
  background: var(--soft);
  box-shadow: inset 3px 0 var(--accent);
}
.compact .topic[aria-current] .name {
  color: var(--accent);
  font-weight: 600;
}
.compact .chips a {
  font-size: 12px;
  padding: 5px;
}
@media (max-width: 850px) {
  .scope {
    grid-template-columns: 1fr;
  }
  .compact .entries {
    max-height: 32dvh;
  }
  .overview {
    grid-row: 1;
  }
  .stats {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    padding: 10px;
  }
  .stats strong {
    font-size: 18px;
  }
  .map {
    padding: 12px;
    gap: 7px;
  }
  .entries {
    max-height: none;
  }
}
</style>
