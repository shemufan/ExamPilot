<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import type { components } from "../../types/api.generated";
import { useCourses } from "../../workspace/courses";
import { formatUserError } from "../../workspace/jobPresentation";
import { showToast } from "../../workspace/toast";
import { isCourseExamExpired } from "../plan/courseScope";
import {
  CONSENT_CATEGORY_LABELS,
  CONSENT_DATA_CATEGORIES,
  CONSENT_PURPOSE_LABELS,
  createConsent,
  listConsents,
  revokeConsent,
} from "./data";

type Schema = components["schemas"];

const allPurposes = Object.keys(
  CONSENT_PURPOSE_LABELS,
) as Schema["ConsentPurpose"][];

const { courses, refresh: loadCourses } = useCourses();
const consents = ref<Schema["ModelConsent"][]>([]);
const selectedPurposes = ref<Schema["ConsentPurpose"][]>([...allPurposes]);
const selectedCourseIds = ref<string[]>([]);
const coursesInitialized = ref(false);
const durationHours = ref(24);
const expiresInSeconds = computed(() => {
  const hours = Number(durationHours.value);
  if (!Number.isFinite(hours)) return 86400;
  return Math.min(86400, Math.max(60, Math.round(hours * 3600)));
});
// 严禁默认勾选授权确认（遵循 interface-contracts.md 公共授权约定）
const explicitAgree = ref(false);
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const recordFilter = ref<"active" | "all">("active");
const filteredConsents = computed(() =>
  recordFilter.value === "active"
    ? consents.value.filter((item) => item.status === "active")
    : consents.value,
);
const activeConsentCount = computed(
  () => consents.value.filter((item) => item.status === "active").length,
);

const requiredCategories = computed<Schema["DataCategory"][]>(() => {
  const seen = new Set<Schema["DataCategory"]>();
  for (const purpose of selectedPurposes.value) {
    for (const cat of CONSENT_DATA_CATEGORIES[purpose]) {
      seen.add(cat);
    }
  }
  return Array.from(seen);
});

const activeCourses = computed(() =>
  courses.value.filter((course) => !isCourseExamExpired(course)),
);
const expiredCourses = computed(() =>
  courses.value.filter((course) => isCourseExamExpired(course)),
);
const planningOnlyPurpose = computed(
  () =>
    selectedPurposes.value.length === 1 &&
    selectedPurposes.value[0] === "plan_generation",
);

const plannedGrants = computed(() => {
  const courseIds = selectedCourseIds.value.slice(0, 10);
  if (!courseIds.length || !selectedPurposes.value.length) return [];
  const plan: Array<{
    purpose: Schema["ConsentPurpose"];
    courseIds: string[];
  }> = [];
  for (const purpose of selectedPurposes.value) {
    if (purpose === "plan_generation") {
      plan.push({ purpose, courseIds });
    } else {
      for (const courseId of courseIds) {
        plan.push({ purpose, courseIds: [courseId] });
      }
    }
  }
  return plan;
});

watch(
  courses,
  (items) => {
    const validIds = new Set(items.map((item) => item.id));
    selectedCourseIds.value = selectedCourseIds.value.filter((id) =>
      validIds.has(id),
    );
    if (!coursesInitialized.value && items.length) {
      selectedCourseIds.value = items
        .filter((item) => !isCourseExamExpired(item))
        .slice(0, 10)
        .map((item) => item.id);
      coursesInitialized.value = true;
    }
  },
  { immediate: true },
);

watch(planningOnlyPurpose, (onlyPlan) => {
  if (!onlyPlan) return;
  const expiredIds = new Set(expiredCourses.value.map((c) => c.id));
  if (selectedCourseIds.value.some((id) => expiredIds.has(id))) {
    selectedCourseIds.value = selectedCourseIds.value.filter(
      (id) => !expiredIds.has(id),
    );
  }
});

watch(
  [selectedPurposes, selectedCourseIds, durationHours],
  () => {
    explicitAgree.value = false;
  },
  { deep: true },
);

async function load() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    consents.value = await listConsents();
  } catch (cause) {
    error.value = formatUserError(cause, "无法读取模型授权记录。");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadCourses();
  void load();
});

function togglePurpose(purpose: Schema["ConsentPurpose"]) {
  selectedPurposes.value = selectedPurposes.value.includes(purpose)
    ? selectedPurposes.value.filter((item) => item !== purpose)
    : [...selectedPurposes.value, purpose];
}

function toggleCourse(courseId: string) {
  if (selectedCourseIds.value.includes(courseId)) {
    selectedCourseIds.value = selectedCourseIds.value.filter(
      (id) => id !== courseId,
    );
    return;
  }
  if (selectedCourseIds.value.length >= 10) return;
  selectedCourseIds.value = [...selectedCourseIds.value, courseId];
}

async function grant() {
  if (
    mockEnabled ||
    busy.value ||
    !explicitAgree.value ||
    !plannedGrants.value.length
  )
    return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  const tasks = [...plannedGrants.value];
  let succeeded = 0;
  const failures: string[] = [];
  try {
    for (const item of tasks) {
      try {
        await createConsent(
          item.purpose,
          item.courseIds,
          Number(expiresInSeconds.value),
          crypto.randomUUID(),
        );
        succeeded++;
      } catch (cause) {
        failures.push(
          `${CONSENT_PURPOSE_LABELS[item.purpose]}（${formatCourseNames(item.courseIds)}：${formatUserError(cause, "创建失败")}）`,
        );
      }
    }
    explicitAgree.value = false;
    if (failures.length) {
      error.value = `已创建 ${succeeded} / ${tasks.length} 条授权；以下项未创建：${failures.join("；")}`;
    } else {
      notice.value = `已创建 ${succeeded} 条模型授权。`;
      showToast(`已创建 ${succeeded} 条模型授权`);
    }
    await load();
  } finally {
    busy.value = false;
  }
}

const statusLabels: Record<Schema["ConsentStatus"], string> = {
  active: "生效中",
  revoked: "已撤销",
  expired: "已过期",
};

const durationPresets = [
  { label: "1 小时", hours: 1, seconds: 3600 },
  { label: "6 小时", hours: 6, seconds: 21600 },
  { label: "12 小时", hours: 12, seconds: 43200 },
  { label: "24 小时", hours: 24, seconds: 86400 },
] as const;

function formatCourseNames(ids: string[]) {
  return ids
    .map(
      (id) =>
        courses.value.find((course) => course.id === id)?.name ??
        id.slice(0, 8),
    )
    .join("、");
}

function formatExpiry(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

async function revoke(id: string) {
  if (mockEnabled || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await revokeConsent(id);
    notice.value = "模型授权已撤销。";
    showToast("模型授权已撤销");
    await load();
  } catch (cause) {
    error.value = formatUserError(cause, "撤销授权失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="consents-title">
    <nav class="ep-breadcrumb" aria-label="面包屑">
      <RouterLink to="/settings">设置中心</RouterLink>
      <span aria-hidden="true">/</span>
      <strong aria-current="page">模型授权</strong>
    </nav>
    <header class="ep-page-head">
      <div>
        <h1 id="consents-title">模型授权管理</h1>
      </div>
    </header>
    <p v-if="mockEnabled" class="ep-banner">当前为本地演示模式。</p>
    <p v-if="loading" class="ep-banner" role="status">正在加载授权记录…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }}
      <button v-if="!mockEnabled" type="button" @click="load">重试</button>
    </p>
    <p v-if="notice" class="ep-banner" role="status">{{ notice }}</p>

    <div v-if="!mockEnabled" class="ep-grid consents-grid">
      <form class="ep-card ep-fields" @submit.prevent="grant">
        <h2>新建外部模型授权</h2>
        <div class="consent-group">
          <div class="ep-card-head">
            <strong class="consent-label">
              授权用途（已选 {{ selectedPurposes.length }} /
              {{ allPurposes.length }}）
            </strong>
            <div class="ep-actions consent-presets">
              <button
                type="button"
                class="ep-btn-sm tone-teal"
                @click="selectedPurposes = [...allPurposes]"
              >
                全选
              </button>
              <button
                type="button"
                class="ep-btn-sm"
                @click="selectedPurposes = []"
              >
                清空
              </button>
            </div>
          </div>
          <ul class="ep-list consent-course-list">
            <li v-for="key in allPurposes" :key="key">
              <label class="consent-course-option">
                <input
                  type="checkbox"
                  :checked="selectedPurposes.includes(key)"
                  @change="togglePurpose(key)"
                />
                <span>{{ CONSENT_PURPOSE_LABELS[key] }}</span>
              </label>
            </li>
          </ul>
        </div>
        <div class="consent-group">
          <div class="ep-card-head">
            <strong class="consent-label">
              授权课程（已选 {{ selectedCourseIds.length }} /
              {{ Math.min(activeCourses.length, 10) }}）
            </strong>
            <div
              v-if="activeCourses.length > 1"
              class="ep-actions consent-presets"
            >
              <button
                type="button"
                class="ep-btn-sm tone-teal"
                @click="
                  selectedCourseIds = activeCourses
                    .slice(0, 10)
                    .map((item) => item.id)
                "
              >
                全选进行中课程
              </button>
              <button
                type="button"
                class="ep-btn-sm"
                @click="selectedCourseIds = []"
              >
                清空
              </button>
            </div>
          </div>
          <div v-if="!courses.length" class="ep-empty ep-card-head">
            <span>暂无课程</span>
            <RouterLink class="ep-button ep-btn-sm tone-teal" to="/courses"
              >创建课程</RouterLink
            >
          </div>
          <template v-else>
            <p v-if="!activeCourses.length" class="consent-meta">
              当前没有尚未结束考试的课程。
            </p>
            <ul v-else class="ep-list consent-course-list ep-scroll-list">
              <li v-for="course in activeCourses" :key="course.id">
                <label class="consent-course-option">
                  <input
                    type="checkbox"
                    :checked="selectedCourseIds.includes(course.id)"
                    @change="toggleCourse(course.id)"
                  />
                  <span>{{ course.name }}</span>
                </label>
              </li>
            </ul>
            <details v-if="expiredCourses.length" class="consent-expired-group">
              <summary class="consent-meta">
                已结束考试的课程（{{ expiredCourses.length }}
                门，默认不参与新授权）
              </summary>
              <ul class="ep-list consent-course-list">
                <li v-for="course in expiredCourses" :key="course.id">
                  <label
                    class="consent-course-option consent-course-expired"
                    :data-disabled="planningOnlyPurpose || undefined"
                  >
                    <input
                      type="checkbox"
                      :disabled="planningOnlyPurpose"
                      :checked="selectedCourseIds.includes(course.id)"
                      @change="toggleCourse(course.id)"
                    />
                    <span>{{ course.name }}</span>
                    <span class="ep-badge">考试已结束</span>
                  </label>
                </li>
              </ul>
            </details>
          </template>
        </div>
        <div class="consent-group">
          <strong class="consent-label">本批授权涉及的数据类别</strong>
          <div v-if="requiredCategories.length" class="consent-tags">
            <span
              v-for="cat in requiredCategories"
              :key="cat"
              class="ep-badge"
              >{{ CONSENT_CATEGORY_LABELS[cat] ?? cat }}</span
            >
          </div>
          <span v-else class="ep-muted">请至少选择一项授权用途</span>
        </div>
        <div class="consent-group">
          <strong class="consent-label">授权有效时长</strong>
          <div class="ep-actions consent-presets">
            <button
              v-for="preset in durationPresets"
              :key="preset.hours"
              type="button"
              :aria-pressed="durationHours === preset.hours"
              @click="durationHours = preset.hours"
            >
              {{ preset.label }}
            </button>
          </div>
          <div class="consent-duration-custom">
            <label for="consent-hours">自定义时长</label>
            <input
              id="consent-hours"
              v-model.number="durationHours"
              type="number"
              class="ep-control consent-hours-input"
              min="0.5"
              max="24"
              step="0.5"
              required
            />
            <span class="consent-meta">小时（0.5–24 小时）</span>
          </div>
        </div>
        <p v-if="plannedGrants.length" class="consent-meta">
          将按当前选择创建 {{ plannedGrants.length }} 条授权记录<template
            v-if="
              selectedPurposes.includes('plan_generation') &&
              selectedCourseIds.length > 1
            "
            >（计划用途合并为 1
            条多课授权，可覆盖所选课程的全部及任意局部组合；其余用途按课程逐条创建）</template
          >。
        </p>
        <label class="consent-confirm">
          <input v-model="explicitAgree" type="checkbox" />
          我已确认上述用途、课程范围和数据类别，同意发起本次外部模型授权
        </label>
        <button
          class="primary"
          type="submit"
          :disabled="busy || !explicitAgree || !plannedGrants.length"
        >
          {{ busy ? "正在提交…" : "确认授权" }}
        </button>
      </form>

      <article class="ep-card">
        <header class="ep-card-head">
          <h2>已有授权记录</h2>
          <div
            v-if="consents.length"
            class="ep-tabs consent-filter-tabs"
            role="group"
            aria-label="筛选授权状态"
          >
            <button
              type="button"
              :aria-pressed="recordFilter === 'active'"
              @click="recordFilter = 'active'"
            >
              生效中 {{ activeConsentCount }}
            </button>
            <button
              type="button"
              :aria-pressed="recordFilter === 'all'"
              @click="recordFilter = 'all'"
            >
              全部 {{ consents.length }}
            </button>
          </div>
        </header>
        <p v-if="!consents.length && !loading" class="ep-empty">暂无授权记录</p>
        <p v-else-if="!filteredConsents.length" class="ep-empty">
          暂无生效中的授权
        </p>
        <ul v-else class="ep-list consent-record-list ep-scroll-list">
          <li
            v-for="item in filteredConsents"
            :key="item.id"
            class="consent-record-row"
            :data-inactive="item.status !== 'active'"
          >
            <div class="ep-card-head">
              <strong>{{ CONSENT_PURPOSE_LABELS[item.purpose] }}</strong>
              <span
                class="ep-badge"
                :data-state="item.status === 'active' ? 'ready' : undefined"
                >{{ statusLabels[item.status] ?? item.status }}</span
              >
            </div>
            <p class="consent-meta">
              课程：{{ formatCourseNames(item.courseIds) }} · 过期时间：{{
                formatExpiry(item.expiresAt)
              }}
            </p>
            <p class="consent-meta">
              数据类别：{{
                item.dataCategories
                  .map((cat) => CONSENT_CATEGORY_LABELS[cat] ?? cat)
                  .join("、")
              }}
            </p>
            <div v-if="item.status === 'active'" class="ep-actions">
              <button
                type="button"
                class="ep-btn-sm tone-danger"
                :disabled="busy"
                @click="revoke(item.id)"
              >
                撤销授权
              </button>
            </div>
          </li>
        </ul>
      </article>
    </div>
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
.consent-expired-group {
  margin-top: 6px;
}
.consent-expired-group summary {
  cursor: pointer;
  margin-bottom: 6px;
}
.consent-course-expired {
  opacity: 0.78;
}
.consent-course-expired .ep-badge {
  margin-inline-start: auto;
}
.consent-course-expired[data-disabled="true"] {
  opacity: 0.55;
  cursor: not-allowed;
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
.consent-duration-custom {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.consent-duration-custom label {
  display: inline;
  font-size: var(--text-caption);
  color: var(--muted);
}
.consent-hours-input {
  width: 88px;
  min-height: 34px;
  padding: 5px 10px;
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
</style>
