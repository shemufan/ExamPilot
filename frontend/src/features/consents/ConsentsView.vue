<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import type { components } from "../../types/api.generated";
import { useCourses } from "../../workspace/courses";
import {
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
    <h1 id="consents-title">模型授权管理</h1>
    <p class="intro">
      外部模型调用前须由本人显式授予课程范围与数据类别权限，随时可撤销。
    </p>
    <p v-if="mockEnabled" class="ep-hint">
      当前为本地 Mock 模式；真实模型授权对接后端
      <code>/api/model-consents</code>，不会在 Mock 中伪造授权。
    </p>
    <p v-if="loading" role="status">正在加载授权记录…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }}
      <button v-if="!mockEnabled" type="button" @click="load">重试</button>
    </p>
    <p v-if="notice" role="status">{{ notice }}</p>

    <div v-if="!mockEnabled" class="ep-grid">
      <form class="ep-card ep-fields" @submit.prevent="grant">
        <h2>新建外部模型授权</h2>
        <label
          >授权用途<select v-model="purpose">
            <option
              v-for="(label, key) in CONSENT_PURPOSE_LABELS"
              :key="key"
              :value="key"
            >
              {{ label }}
            </option>
          </select></label
        >
        <div>
          <p>
            授权课程（{{
              multiCourseAllowed ? "可多选 1–10 门" : "本用途限选 1 门"
            }}）：
          </p>
          <p v-if="!courses.length" class="ep-hint">请先创建课程。</p>
          <ul class="ep-list">
            <li v-for="course in courses" :key="course.id">
              <label>
                <input
                  :type="multiCourseAllowed ? 'checkbox' : 'radio'"
                  name="consent-course"
                  :checked="selectedCourseIds.includes(course.id)"
                  @change="toggleCourse(course.id)"
                />
                {{ course.name }}
              </label>
            </li>
          </ul>
        </div>
        <div>
          <p>本用途固定提交的数据类别：</p>
          <p class="ep-hint">{{ requiredCategories.join("、") }}</p>
        </div>
        <label
          >有效期（秒，60–86400）<input
            v-model.number="expiresInSeconds"
            type="number"
            min="60"
            max="86400"
            required
        /></label>
        <label>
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
        <h2>已有授权记录</h2>
        <p v-if="!consents.length && !loading">暂无授权记录。</p>
        <ul class="ep-list">
          <li v-for="item in consents" :key="item.id" class="ep-card">
            <strong>{{ CONSENT_PURPOSE_LABELS[item.purpose] }}</strong> ·
            <span class="ep-badge">{{ item.status }}</span>
            <div>课程：{{ item.courseIds.join("、") }}</div>
            <div>数据类别：{{ item.dataCategories.join("、") }}</div>
            <div>过期时间：{{ item.expiresAt }}</div>
            <button
              v-if="item.status === 'active'"
              type="button"
              :disabled="busy"
              @click="revoke(item.id)"
            >
              撤销授权
            </button>
          </li>
        </ul>
      </article>
    </div>
  </section>
</template>
