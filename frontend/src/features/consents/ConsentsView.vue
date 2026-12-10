<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import type { components } from "../../types/api.generated";
import { useCourses } from "../../workspace/courses";
import {
  CONSENT_CATEGORY_LABELS,
  CONSENT_DATA_CATEGORIES,
  CONSENT_PURPOSE_LABELS,
  createConsent,
  listConsents,
  revokeConsent,
} from "./data";

type Schema = components["schemas"];

const { courses, selected, refresh: loadCourses } = useCourses();
const consents = ref<Schema["ModelConsent"][]>([]);
const purpose = ref<Schema["ConsentPurpose"]>("material_processing");
const selectedCourseIds = ref<string[]>([]);
const expiresInSeconds = ref(86400);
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

const requiredCategories = computed(
  () => CONSENT_DATA_CATEGORIES[purpose.value],
);
const multiCourseAllowed = computed(() => purpose.value === "plan_generation");

watch(
  [() => selected.value?.id, purpose],
  ([id]) => {
    if (!multiCourseAllowed.value) {
      selectedCourseIds.value = id ? [id] : [];
    } else if (!selectedCourseIds.value.length && id) {
      selectedCourseIds.value = [id];
    }
    explicitAgree.value = false;
  },
  { immediate: true },
);

async function load() {
  if (mockEnabled || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    consents.value = await listConsents();
  } catch (cause) {
    error.value =
      cause instanceof ApiError
        ? `${cause.code} · ${cause.message}`
        : cause instanceof Error
          ? cause.message
          : "无法读取模型授权记录。";
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadCourses();
  void load();
});

function toggleCourse(courseId: string) {
  if (!multiCourseAllowed.value) {
    selectedCourseIds.value = [courseId];
    return;
  }
  selectedCourseIds.value = selectedCourseIds.value.includes(courseId)
    ? selectedCourseIds.value.filter((id) => id !== courseId)
    : [...selectedCourseIds.value, courseId];
}

async function grant() {
  if (mockEnabled || busy.value || !explicitAgree.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const created = await createConsent(
      purpose.value,
      selectedCourseIds.value,
      Number(expiresInSeconds.value),
      crypto.randomUUID(),
    );
    explicitAgree.value = false;
    notice.value = `已创建授权 ${created.id}。`;
    await load();
  } catch (cause) {
    error.value =
      cause instanceof ApiError
        ? `${cause.code} · ${cause.message}`
        : cause instanceof Error
          ? cause.message
          : "创建授权失败。";
  } finally {
    busy.value = false;
  }
}

const purposeOptions = (
  Object.keys(CONSENT_PURPOSE_LABELS) as Schema["ConsentPurpose"][]
).map((value) => ({ value, label: CONSENT_PURPOSE_LABELS[value] }));
const statusLabels: Record<Schema["ConsentStatus"], string> = {
  active: "生效中",
  revoked: "已撤销",
  expired: "已过期",
};

const durationPresets = [
  { label: "1 小时", seconds: 3600 },
  { label: "6 小时", seconds: 21600 },
  { label: "24 小时", seconds: 86400 },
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
    notice.value = `授权 ${id} 已撤销。`;
    await load();
  } catch (cause) {
    error.value =
      cause instanceof ApiError
        ? `${cause.code} · ${cause.message}`
        : cause instanceof Error
          ? cause.message
          : "撤销授权失败。";
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="consents-title">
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
        <label
          >授权用途
          <AppSelect
            v-model="purpose"
            :options="purposeOptions"
            aria-label="授权用途"
          />
        </label>
        <div class="consent-group">
          <div class="ep-card-head">
            <strong class="consent-label">
              授权课程（{{
                multiCourseAllowed ? "可多选 1–10 门" : "本用途限选 1 门"
              }}）
            </strong>
            <div
              v-if="multiCourseAllowed && courses.length > 1"
              class="ep-actions consent-presets"
            >
              <button
                type="button"
                class="ep-btn-sm tone-teal"
                @click="
                  selectedCourseIds = courses
                    .slice(0, 10)
                    .map((item) => item.id)
                "
              >
                全选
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
          <ul v-else class="ep-list consent-course-list">
            <li v-for="course in courses" :key="course.id">
              <label class="consent-course-option">
                <input
                  :type="multiCourseAllowed ? 'checkbox' : 'radio'"
                  name="consent-course"
                  :checked="selectedCourseIds.includes(course.id)"
                  @change="toggleCourse(course.id)"
                />
                <span>{{ course.name }}</span>
              </label>
            </li>
          </ul>
        </div>
        <div class="consent-group">
          <strong class="consent-label">本用途发送的数据类别</strong>
          <div class="consent-tags">
            <span
              v-for="cat in requiredCategories"
              :key="cat"
              class="ep-badge"
              >{{ CONSENT_CATEGORY_LABELS[cat] ?? cat }}</span
            >
          </div>
        </div>
        <div class="consent-group">
          <label
            >有效期（秒，60–86400）<input
              v-model.number="expiresInSeconds"
              type="number"
              min="60"
              max="86400"
              required
          /></label>
          <div class="ep-actions consent-presets">
            <button
              v-for="preset in durationPresets"
              :key="preset.seconds"
              type="button"
              :aria-pressed="expiresInSeconds === preset.seconds"
              @click="expiresInSeconds = preset.seconds"
            >
              {{ preset.label }}
            </button>
          </div>
        </div>
        <label class="consent-confirm">
          <input v-model="explicitAgree" type="checkbox" />
          我已确认上述用途、课程范围和数据类别，同意发起本次外部模型授权
        </label>
        <button
          class="primary"
          type="submit"
          :disabled="busy || !explicitAgree || !selectedCourseIds.length"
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
        <ul v-else class="ep-list consent-record-list">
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
  display: grid;
  gap: 8px;
}
.consent-label {
  font-size: 12px;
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
  border-radius: 8px;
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
  font-size: 12px;
}
.consent-presets button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  border-color: var(--soft-line);
}
.consent-confirm {
  padding: 11px 12px;
  border: 1px solid var(--line-soft);
  border-radius: 8px;
  background: var(--surface-alt);
  font-size: 12.5px;
  line-height: 1.5;
}
.consent-record-list {
  gap: 0;
  margin-top: 14px;
  border-top: 1px solid var(--line-soft);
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
  font-size: 12px;
}
</style>
