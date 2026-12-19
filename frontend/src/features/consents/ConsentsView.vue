<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { useSession } from "../../workspace/session";
import { useCourses } from "../../workspace/courses";
import { formatUserError } from "../../workspace/jobPresentation";
import {
  FEATURES,
  type Feature,
  CONSENT_DATA_CATEGORIES,
  CONSENT_CATEGORY_LABELS,
  CONSENT_PURPOSE_LABELS,
  coversFeature,
  createConsent,
  LONG_TERM,
  listConsents,
  revokeConsent,
} from "./data";
const { user } = useSession();
const { courses, refresh } = useCourses();
const records = ref<Awaited<ReturnType<typeof listConsents>>>([]);
const selected = ref<Feature[]>([]);
const agreed = ref(false);
const error = ref("");
const notice = ref("");
const busy = ref(false);
const loading = ref(false);
const loaded = ref(false);
const filter = ref<"active" | "all">("active");
const confirm = ref<HTMLDialogElement>();
const target = ref<{ purpose: Feature; id: string }>();
let revision = 0;
const rows = computed(() =>
  FEATURES.map((purpose) => {
    const account = records.value.find((item) => coversFeature(item, purpose));
    const legacy = records.value.filter(
      (item) =>
        item.status === "active" &&
        item.purpose === purpose &&
        item.courseIds.length,
    );
    const names = [...new Set(legacy.flatMap((item) => item.courseIds))].map(
      (id) => courses.value.find((c) => c.id === id)?.name ?? id.slice(0, 8),
    );
    const current = account ?? legacy[0];
    const past = records.value.find(
      (item) => item.purpose === purpose || item.purpose === "ai_learning_v1",
    );
    return {
      purpose,
      account,
      current,
      names,
      status: current
        ? "生效中"
        : past?.status === "expired"
          ? "已过期"
          : past
            ? "已撤销"
            : "未开启",
    };
  }),
);
const pending = computed(() =>
  rows.value.filter((row) => !row.account).map((row) => row.purpose),
);
const active = computed(() => rows.value.filter((row) => row.current));
const visible = computed(() =>
  filter.value === "active" ? active.value : rows.value,
);
const categories = computed(() => [
  ...new Set(selected.value.flatMap((key) => CONSENT_DATA_CATEGORIES[key])),
]);
watch(
  selected,
  () => {
    agreed.value = false;
  },
  { deep: true },
);
async function load() {
  const seq = ++revision;
  error.value = "";
  loaded.value = false;
  agreed.value = false;
  selected.value = [];
  if (mockEnabled || !user.value) return;
  loading.value = true;
  try {
    const items = await listConsents();
    if (seq !== revision) return;
    records.value = items;
    loaded.value = true;
    if (!active.value.length) filter.value = "all";
  } catch (cause) {
    if (seq === revision)
      error.value = formatUserError(cause, "无法读取授权记录。");
  } finally {
    if (seq === revision) loading.value = false;
  }
}
watch(
  () => user.value?.id,
  () => {
    confirm.value?.close();
    records.value = [];
    busy.value = false;
    notice.value = "";
    if (user.value && !mockEnabled) void refresh();
    void load();
  },
  { immediate: true },
);
async function change(action: () => Promise<void>, message: string) {
  if (busy.value || !loaded.value) return;
  const seq = revision;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await action();
    if (seq === revision) notice.value = message;
  } catch (cause) {
    if (seq === revision)
      notice.value = formatUserError(
        cause,
        "未能完成全部操作，请核对当前授权状态。",
      );
  } finally {
    if (seq === revision) {
      busy.value = false;
      await load();
    }
  }
}
async function grant() {
  if (!agreed.value || !selected.value.length) return;
  const tasks = [...selected.value];
  const seq = revision;
  await change(async () => {
    if (tasks.length === FEATURES.length) {
      await createConsent("ai_learning_v1", [], LONG_TERM, crypto.randomUUID());
      return;
    }
    for (const key of tasks) {
      if (seq !== revision) return;
      await createConsent(key, [], LONG_TERM, crypto.randomUUID());
    }
  }, "已更新所选功能的长期授权。");
}
function revoke() {
  const item = target.value;
  confirm.value?.close();
  if (item)
    void change(
      () => revokeConsent(item.id, item.purpose),
      "已撤销「" + CONSENT_PURPOSE_LABELS[item.purpose] + "」，其他功能不变。",
    );
}
</script>
<template>
  <section aria-labelledby="consents-title">
    <nav class="ep-breadcrumb" aria-label="面包屑">
      <RouterLink to="/settings">设置中心</RouterLink
      ><span aria-hidden="true">/</span
      ><strong aria-current="page">模型授权</strong>
    </nav>
    <header class="ep-page-head">
      <h1 id="consents-title">模型授权管理</h1>
    </header>
    <p v-if="mockEnabled" class="ep-banner">当前为本地演示模式。</p>
    <p v-if="loading" class="ep-banner" role="status">正在加载授权记录…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }} <button @click="load">重试</button>
    </p>
    <p v-if="notice" class="ep-banner" role="status">{{ notice }}</p>
    <div v-if="loaded" class="ep-grid consents-grid">
      <form class="ep-card ep-fields" @submit.prevent="grant">
        <h2>新建外部模型授权</h2>
        <div class="consent-group">
          <div class="ep-card-head">
            <strong class="consent-label"
              >授权用途（已选 {{ selected.length }} /
              {{ FEATURES.length }}）</strong
            >
            <div class="ep-actions consent-presets">
              <button
                type="button"
                :disabled="busy || !pending.length"
                @click="selected = [...pending]"
              >
                全选
              </button>
              <button
                type="button"
                :disabled="busy || !selected.length"
                @click="selected = []"
              >
                清空
              </button>
            </div>
          </div>
          <ul class="ep-list consent-course-list">
            <li v-for="row in rows" :key="row.purpose">
              <label class="consent-course-option"
                ><input
                  type="checkbox"
                  v-model="selected"
                  :value="row.purpose"
                  :disabled="busy || !!row.account"
                />
                <span>{{ CONSENT_PURPOSE_LABELS[row.purpose] }}</span>
                <span v-if="row.account" class="ep-badge" data-state="ready"
                  >已授权</span
                >
                <span v-else-if="row.current" class="ep-badge">部分课程</span>
              </label>
            </li>
          </ul>
        </div>
        <div class="consent-group">
          <strong class="consent-label">授权范围</strong>
          <div class="consent-tags">
            <span class="ep-badge">当前及新增课程</span
            ><span class="ep-badge">长期有效</span>
          </div>
          <p class="consent-meta">
            可随时按功能撤销。再次开启某一项不会恢复其他已撤销的功能。
          </p>
        </div>
        <div class="consent-group">
          <strong class="consent-label">本批授权涉及的数据类别</strong>
          <div class="consent-tags" v-if="categories.length">
            <span v-for="cat in categories" :key="cat" class="ep-badge">{{
              CONSENT_CATEGORY_LABELS[cat]
            }}</span>
          </div>
          <p v-else class="consent-meta">
            {{ pending.length ? "请选择要开启的功能" : "全部功能均已长期授权" }}
          </p>
        </div>
        <label class="consent-confirm"
          ><input
            type="checkbox"
            v-model="agreed"
            :disabled="busy || !selected.length"
          />
          我同意 ExamPilot
          按所选用途将必要的课程资料和学习数据发送至外部大模型处理。</label
        >
        <button
          class="primary"
          type="submit"
          :disabled="busy || !selected.length || !agreed"
        >
          确认授权
        </button>
      </form>
      <article class="ep-card">
        <header class="ep-card-head">
          <h2>已有授权记录</h2>
          <div
            class="ep-tabs consent-filter-tabs"
            role="group"
            aria-label="筛选授权状态"
          >
            <button
              :aria-pressed="filter === 'active'"
              @click="filter = 'active'"
            >
              生效中 {{ active.length }}
            </button>
            <button :aria-pressed="filter === 'all'" @click="filter = 'all'">
              全部 {{ rows.length }}
            </button>
          </div>
        </header>
        <p v-if="!visible.length" class="ep-empty">暂无生效中的授权</p>
        <ul v-else class="ep-list consent-record-list ep-scroll-list">
          <li
            v-for="row in visible"
            :key="row.purpose"
            class="consent-record-row"
            :data-inactive="!row.current"
          >
            <div class="ep-card-head">
              <strong>{{ CONSENT_PURPOSE_LABELS[row.purpose] }}</strong>
              <span
                class="ep-badge"
                :data-state="row.current ? 'ready' : undefined"
                >{{ row.status }}</span
              >
            </div>
            <p v-if="row.account" class="consent-meta">
              课程：当前及新增课程 · 长期有效
            </p>
            <p v-else-if="row.current" class="consent-meta">
              课程：{{ row.names.join("、") }} · 原限时授权
            </p>
            <p class="consent-meta">
              数据类别：{{
                CONSENT_DATA_CATEGORIES[row.purpose]
                  .map((cat) => CONSENT_CATEGORY_LABELS[cat])
                  .join("、")
              }}
            </p>
            <div class="ep-actions" v-if="row.current">
              <button
                class="ep-btn-sm tone-danger"
                :disabled="busy"
                @click="
                  target = { purpose: row.purpose, id: row.current.id };
                  confirm?.showModal();
                "
              >
                撤销授权
              </button>
            </div>
          </li>
        </ul>
      </article>
    </div>
    <dialog class="ep-dialog" ref="confirm" aria-labelledby="revoke-title">
      <h2 id="revoke-title">撤销此功能的授权？</h2>
      <p v-if="target">
        将撤销所有课程的「{{
          CONSENT_PURPOSE_LABELS[target.purpose]
        }}」授权，包括原有限时授权。该功能正在执行的任务可能中断，其他功能不受影响。
      </p>
      <div class="ep-actions">
        <button @click="confirm?.close()">取消</button
        ><button class="tone-danger" @click="revoke">确认撤销</button>
      </div>
    </dialog>
  </section>
</template>
<style scoped>
.consents-grid {
  align-items: start;
}
.consent-group {
  min-width: 0;
  overflow-wrap: anywhere;
  display: grid;
  gap: var(--space-2);
}
.consent-label {
  font-size: var(--text-caption);
  font-weight: 600;
  color: var(--muted);
}
.consent-course-list {
  margin: 0;
  gap: 6px;
}
.consent-course-option {
  padding: 9px 11px;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-control);
  background: var(--surface-alt);
  cursor: pointer;
}
.consent-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.consent-presets button {
  min-height: 28px;
  padding: 2px 10px;
  font-size: var(--text-caption);
}
.consent-presets button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  border-color: var(--soft-line);
}
.consent-confirm {
  transition: border-color var(--ease);
  padding: 11px 12px;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-control);
  background: var(--surface-alt);
  font-size: var(--text-ui);
  line-height: 1.5;
}
.consent-record-list {
  gap: 0;
  margin-top: 14px;
  border-top: 1px solid var(--line-soft);
  max-height: 560px;
  overflow-y: auto;
  scrollbar-width: thin;
  padding-right: 4px;
}
@media (max-width: 760px) {
  .consent-record-list {
    max-height: 52dvh;
  }
}
.consent-record-row {
  display: grid;
  gap: 6px;
  padding: 14px 0;
  border-bottom: 1px solid var(--line-soft);
}
.consent-record-row[data-inactive="true"] {
  opacity: 0.65;
}
.consent-filter-tabs {
  flex: none;
}
.consent-record-row:last-child {
  border-bottom: 0;
}
.consent-meta {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-caption);
}
.consent-confirm:has(input:checked) {
  background: var(--soft);
  border-color: var(--soft-line);
}
.consent-course-option {
  display: flex;
  gap: 8px;
  align-items: center;
}
.consent-course-option .ep-badge {
  margin-left: auto;
}
.consent-course-option:has(input:disabled) {
  cursor: default;
}
.consent-course-option:has(input:checked) {
  border-color: var(--soft-line);
  background: var(--soft);
}
dialog {
  padding: 24px;
  max-width: min(440px, 90vw);
}
dialog p {
  line-height: 1.7;
}
</style>
