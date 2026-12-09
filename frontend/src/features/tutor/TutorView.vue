<script setup lang="ts">
import {
  ChatDotRound,
  CircleCheck,
  Document,
  Position,
  User,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
import {
  listMaterials,
  listPages,
  searchCourseSources,
} from "../materials/data";
import { findEvidenceMatch } from "./search";

type Evidence = {
  key: string;
  text: string;
  materialId: string;
  fileName: string;
  page: number;
  valid: boolean;
};
const {
  courses,
  selected,
  select,
  refresh,
  error: courseError,
  loading,
} = useCourses();
const query = ref("");
const messages = ref<HTMLElement | null>(null);
const history = ref<{ question: string; evidence: Evidence[] }[]>([]);
const suggestions = computed(() => {
  if (!mockEnabled) return [];
  if (selected.value?.id === "os") return ["信号量", "进程同步", "银行家算法"];
  if (selected.value?.id === "cn") return ["滑动窗口", "拥塞控制", "累计确认"];
  return [];
});
async function keepLatestVisible() {
  await nextTick();
  messages.value?.scrollTo({ top: messages.value.scrollHeight });
}
const submitted = ref("");
const evidence = ref<Evidence[]>([]);
const total = ref(0);
const busy = ref(false);
const error = ref("");
let generation = 0;
onMounted(refresh);
watch(
  () => selected.value?.id,
  () => {
    generation++;
    query.value = "";
    history.value = [];
    submitted.value = "";
    evidence.value = [];
    total.value = 0;
    busy.value = false;
    error.value = "";
  },
  { flush: "sync" },
);
onUnmounted(() => {
  generation++;
});

async function ask(append = false) {
  const courseId = selected.value?.id;
  const text = append ? submitted.value : query.value.trim();
  if (!courseId || !text || busy.value) return;
  const token = ++generation;
  busy.value = true;
  if (!append && submitted.value && !error.value && submitted.value !== text) {
    history.value = [
      ...history.value,
      { question: submitted.value, evidence: evidence.value },
    ].slice(-12);
  }
  error.value = "";
  submitted.value = text;
  if (!append) {
    query.value = "";
    evidence.value = [];
    total.value = 0;
  }
  try {
    if (!mockEnabled) {
      const response = await searchCourseSources(
        courseId,
        text,
        append ? evidence.value.length : 0,
      );
      if (token !== generation) return;
      const seen = new Set(evidence.value.map((item) => item.key));
      evidence.value = [
        ...evidence.value,
        ...response.items
          .filter((item) => !seen.has(item.chunkId))
          .map((item) => ({
            key: item.chunkId,
            text: item.text,
            materialId: item.source.materialId,
            fileName: item.source.fileName,
            page: item.source.page,
            valid: item.source.valid,
          })),
      ];
      total.value = response.total;
      return;
    }
    const materials = await listMaterials(courseId);
    const all = await Promise.all(
      materials
        .filter((item) => item.status === "ready")
        .map(async (item) => ({
          item,
          pages: await listPages(item.id, item.pageCount),
        })),
    );
    if (token !== generation) return;
    const match = findEvidenceMatch(all, text.toLowerCase());
    if (match) {
      evidence.value = [
        {
          key: match.item.id + ":" + match.page.page,
          text: match.page.text ?? "",
          materialId: match.item.id,
          fileName: match.item.fileName,
          page: match.page.page,
          valid: true,
        },
      ];
      total.value = 1;
    }
  } catch (cause) {
    if (token === generation)
      error.value =
        cause instanceof Error ? cause.message : "资料暂不可读取，可以重试。";
  } finally {
    if (token === generation) {
      busy.value = false;
      void keepLatestVisible();
    }
  }
}
</script>

<template>
  <section aria-labelledby="tutor-title">
    <header class="ep-page-head">
      <div>
        <div class="eyebrow">RAG TUTOR</div>
        <h1 id="tutor-title">资料问答</h1>
        <p class="intro">
          从当前课程资料查找依据，点击引用可以回到对应的原文页。
        </p>
      </div>
      <label v-if="courses.length" class="ep-course-select"
        >当前资料库
        <select
          class="ep-control"
          :value="selected?.id"
          @change="select(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="course in courses" :key="course.id" :value="course.id">
            {{ course.name }}
          </option>
        </select>
      </label>
    </header>
    <p v-if="courseError" class="ep-error" role="alert">
      {{ courseError }} <button type="button" @click="refresh">重试</button>
    </p>
    <p v-if="loading" class="ep-banner" role="status">正在加载课程…</p>
    <div class="tutor-layout">
      <article class="ep-card tutor-panel">
        <header class="ep-card-head tutor-header">
          <div class="ep-row">
            <span class="ep-metric-icon"
              ><ChatDotRound aria-hidden="true"
            /></span>
            <div>
              <h2>ExamPilot 学习助手</h2>
              <small
                ><i class="tutor-live-dot" aria-hidden="true"></i
                >{{ selected?.name ?? "未选课程" }} ·
                {{ mockEnabled ? "示例资料检索" : "课程原文检索" }}</small
              >
            </div>
          </div>
          <span class="ep-badge">来源可查</span>
        </header>
        <div
          ref="messages"
          class="tutor-messages"
          role="log"
          aria-label="资料检索记录"
          tabindex="0"
        >
          <div class="tutor-message">
            <span class="ep-metric-icon"
              ><ChatDotRound aria-hidden="true"
            /></span>
            <p class="tutor-bubble">
              {{
                selected
                  ? "你可以输入一个疑问或关键词。我会列出当前资料库中的相关原文和页码。"
                  : "先在课程与考试中选择一门课程。"
              }}
              <RouterLink v-if="!selected && !loading" to="/courses"
                >前往课程</RouterLink
              >
            </p>
          </div>
          <template v-for="(turn, index) in history" :key="index">
            <div class="tutor-user">
              <p>{{ turn.question }}</p>
              <span class="ep-metric-icon"><User aria-hidden="true" /></span>
            </div>
            <div class="tutor-message">
              <span class="ep-metric-icon"
                ><ChatDotRound aria-hidden="true"
              /></span>
              <div class="tutor-bubble">
                <p v-if="!turn.evidence.length">当前资料库未找到相关原文。</p>
                <div
                  v-for="item in turn.evidence"
                  :key="item.key"
                  class="tutor-excerpt"
                >
                  <p>{{ item.text }}</p>
                  <RouterLink
                    v-if="item.valid"
                    class="ep-button"
                    :to="{
                      path: '/learning',
                      query: {
                        material: item.materialId,
                        page: item.page,
                        ...(mockEnabled ? {} : { chunk: item.key }),
                      },
                    }"
                    ><Document class="ep-icon" aria-hidden="true" />{{
                      item.fileName
                    }}
                    · P.{{ item.page }}</RouterLink
                  ><span v-else class="ep-badge">来源已失效</span>
                </div>
              </div>
            </div>
          </template>
          <template v-if="submitted">
            <div class="tutor-user">
              <p>{{ submitted }}</p>
              <span class="ep-metric-icon"><User aria-hidden="true" /></span>
            </div>
            <div class="tutor-message">
              <span class="ep-metric-icon"
                ><ChatDotRound aria-hidden="true"
              /></span>
              <div class="tutor-bubble">
                <p v-if="busy" role="status">正在查找资料…</p>
                <p v-if="error" class="ep-error" role="alert">
                  {{ error }}
                  <button
                    type="button"
                    @click="
                      query = submitted;
                      ask();
                    "
                  >
                    重试
                  </button>
                </p>
                <p v-if="!busy && !error && !evidence.length">
                  当前课程未找到相关原文。试试更具体的术语，或先查看资料是否已处理完成。
                </p>
                <div
                  v-for="item in evidence"
                  :key="item.key"
                  class="tutor-excerpt"
                >
                  <p>{{ item.text }}</p>
                  <RouterLink
                    v-if="item.valid"
                    class="ep-button"
                    :to="{
                      path: '/learning',
                      query: {
                        material: item.materialId,
                        page: item.page,
                        ...(mockEnabled ? {} : { chunk: item.key }),
                      },
                    }"
                    ><Document class="ep-icon" aria-hidden="true" />{{
                      item.fileName
                    }}
                    · P.{{ item.page }}</RouterLink
                  ><span v-else class="ep-badge">来源已失效</span>
                </div>
                <button
                  v-if="!mockEnabled && evidence.length < total"
                  type="button"
                  :disabled="busy"
                  @click="ask(true)"
                >
                  查看更多结果
                </button>
              </div>
            </div>
          </template>
        </div>
        <div class="tutor-compose">
          <div v-if="suggestions.length" class="ep-actions tutor-suggestions">
            <button
              v-for="term in suggestions"
              :key="term"
              type="button"
              :disabled="busy"
              @click="
                query = term;
                ask();
              "
            >
              {{ term }}
            </button>
          </div>
          <form class="ep-actions tutor-form" @submit.prevent="ask()">
            <input
              v-model="query"
              class="ep-control"
              aria-label="问题或检索词"
              maxlength="1000"
              :disabled="!selected"
              placeholder="输入问题或检索词"
            />
            <button
              type="submit"
              class="primary"
              :disabled="busy || !selected || !query.trim()"
            >
              <Position class="ep-icon" aria-hidden="true" />查找依据
            </button>
          </form>
        </div>
      </article>
      <div class="tutor-sidebar">
        <aside class="ep-card">
          <div class="ep-kicker">SOURCES</div>
          <h2>当前引用</h2>
          <p v-if="!evidence.length" class="ep-empty">
            检索到的来源将在这里列出。
          </p>
          <ul v-else class="ep-list tutor-sources">
            <li v-for="item in evidence" :key="item.key" class="tutor-source">
              <span class="tutor-pdf-badge" aria-hidden="true">PDF</span>
              <RouterLink
                v-if="item.valid"
                :to="{
                  path: '/learning',
                  query: {
                    material: item.materialId,
                    page: item.page,
                    ...(mockEnabled ? {} : { chunk: item.key }),
                  },
                }"
                ><strong>{{ item.fileName }}</strong
                ><small>第 {{ item.page }} 页</small></RouterLink
              >
              <span v-else>{{ item.fileName }} · 来源已失效</span
              ><CircleCheck
                v-if="item.valid"
                class="ep-icon source-valid"
                aria-label="来源有效"
              />
            </li>
          </ul>
        </aside>
        <aside class="ep-card">
          <div class="ep-kicker">RELIABILITY</div>
          <h2>回答边界</h2>
          <ul class="ep-list tutor-guardrails">
            <li>优先使用当前课程上传资料</li>
            <li>保留源文件与页码引用核对</li>
            <li>依据不足时明确说明，切换课程清空会话</li>
          </ul>
          <RouterLink class="ep-button tutor-materials-link" to="/materials"
            >打开课程资料</RouterLink
          >
        </aside>
      </div>
    </div>
  </section>
</template>

<style scoped>
.tutor-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}
.tutor-layout .ep-card {
  margin: 0;
}
.tutor-sidebar {
  display: grid;
  gap: 16px;
}
.tutor-panel {
  padding: 0;
  overflow: hidden;
  min-height: 600px;
  display: flex;
  flex-direction: column;
}
.tutor-header {
  min-height: 66px;
  padding: 12px 18px;
}
.tutor-header small,
.tutor-source small {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  font-size: 11px;
}
.tutor-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #2ca583;
}
.tutor-messages {
  flex: 1;
  min-height: 360px;
  max-height: 560px;
  overflow: auto;
  scrollbar-width: thin;
  border-block: 1px solid var(--line-soft);
  padding: 20px;
  background: var(--surface-alt);
}
.tutor-message,
.tutor-user {
  display: flex;
  align-items: start;
  gap: 9px;
  margin-bottom: 16px;
}
.tutor-user {
  justify-content: end;
}
.tutor-user p,
.tutor-bubble {
  max-width: min(82%, 720px);
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 3px 11px 11px 11px;
  background: var(--surface-elevated);
  overflow-wrap: anywhere;
}
.tutor-user p {
  color: #ffffff;
  border-color: transparent;
  background: var(--accent-fill);
  border-radius: 11px 3px 11px 11px;
}
.tutor-bubble > p,
.tutor-excerpt p {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.75;
}
.tutor-excerpt + .tutor-excerpt {
  margin-top: 10px;
  border-top: 1px solid var(--line-soft);
  padding-top: 10px;
}
.tutor-excerpt .ep-button {
  margin-top: 6px;
  white-space: normal;
  text-align: left;
  font-size: 12px;
}
.tutor-sources {
  gap: 0;
  margin-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.tutor-source {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto;
  gap: 9px;
  align-items: center;
  min-height: 58px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line-soft);
}
.tutor-source:last-child {
  border-bottom: 0;
}
.tutor-pdf-badge {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 9px;
  font-weight: 800;
}
.tutor-source a {
  text-decoration: none;
  min-width: 0;
}
.tutor-source strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}
.source-valid {
  color: var(--positive);
}
.tutor-guardrails {
  gap: 8px;
  margin-top: 12px;
}
.tutor-guardrails li {
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
  color: var(--muted);
  font-size: 12px;
}
.tutor-materials-link {
  margin-top: 12px;
}
.tutor-compose {
  padding: 12px 18px 16px;
  background: var(--surface);
}
.tutor-suggestions {
  margin-bottom: 10px;
}
.tutor-suggestions button {
  min-height: 28px;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 11px;
  color: var(--muted);
}
.tutor-form {
  padding: 6px 8px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface-elevated);
  flex-wrap: nowrap;
}
.tutor-form input {
  flex: 1;
  border: 0;
  background: transparent;
  min-height: 34px;
  padding-inline: 8px;
}
.tutor-form input:focus-visible {
  outline: 0;
}
.tutor-form:focus-within {
  border-color: var(--soft-line);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 14%, transparent);
}
@media (max-width: 890px) {
  .tutor-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
