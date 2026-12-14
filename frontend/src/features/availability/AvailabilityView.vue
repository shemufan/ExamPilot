<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { onBeforeRouteLeave, useRoute } from "vue-router";
import { mockEnabled } from "../../api";
import AppSelect from "../../components/AppSelect.vue";
import type { components } from "../../types/api.generated";
import {
  formatPlanImpactReasons,
  formatUserError,
} from "../../workspace/jobPresentation";
import {
  getAvailability,
  saveAvailability,
  validateAvailabilityDraft,
} from "./data";

import { useSession } from "../../workspace/session";
import {
  mergeWeeklySlots,
  readDraft,
  storeDraft,
  type AvailabilityDraft,
} from "./draft";
type Schema = components["schemas"];

const weekdayNames = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const weekdayOptions = weekdayNames.map((label, idx) => ({
  label,
  value: idx + 1,
}));

const revision = ref(0);
const timezone = ref("Asia/Shanghai");
const planningStartLocal = ref("");
const dailyLimitMinutes = ref<number | string>(180);
const weeklySlots = ref<Schema["WeeklySlot"][]>([
  { weekday: 1, start: "09:00", end: "11:00" },
]);
const dateOverrides = ref<Schema["DateOverride"][]>([]);
const loading = ref(false);
const saving = ref(false);
const error = ref("");
const notice = ref("");
const impactReasons = ref<string[]>([]);
const affectedTaskCount = ref(0);
const savedSnapshot = ref("");
const route = useRoute();
const returnLink = computed(() => {
  switch (route.query.from) {
    case "courses":
      return { to: "/courses", label: "返回我的课程" };
    case "auth":
      return { to: "/auth", label: "返回个人中心" };
    case "preferences":
      return { to: "/preferences", label: "返回偏好设置" };
    case "settings":
      return { to: "/settings", label: "返回设置中心" };
    default:
      return { to: planLink.value, label: "返回复习计划" };
  }
});
const planLink = computed(() => ({
  path: "/plan",
  query: { planCourse: route.query.planCourse },
}));
const hasSlots = computed(
  () =>
    weeklySlots.value.length > 0 ||
    dateOverrides.value.some((day) => day.slots.length > 0),
);

function parseSlotMinutes(value: string) {
  if (value === "24:00") return 24 * 60;
  const match = value.match(/^(\d{2}):(\d{2})$/);
  if (!match) return NaN;
  return Number(match[1]) * 60 + Number(match[2]);
}

const weeklySummary = computed(() => {
  let minutes = 0;
  const days = new Set<number>();
  for (const slot of weeklySlots.value) {
    const start = parseSlotMinutes(slot.start);
    const end = parseSlotMinutes(slot.end);
    if (Number.isFinite(start) && Number.isFinite(end) && end > start) {
      minutes += end - start;
      days.add(slot.weekday);
    }
  }
  return {
    hours: (minutes / 60).toFixed(1),
    days: days.size,
  };
});

const { user } = useSession();
const draftKey = user.value ? "ep:availability:v1:" + user.value.id : "";
const snapshot = computed(() =>
  JSON.stringify({
    revision: revision.value,
    timezone: timezone.value,
    planningStartLocal: planningStartLocal.value,
    dailyLimitMinutes: dailyLimitMinutes.value,
    weeklySlots: weeklySlots.value,
    dateOverrides: dateOverrides.value,
  } satisfies AvailabilityDraft),
);
const hasUnsavedChanges = computed(
  () => !!savedSnapshot.value && snapshot.value !== savedSnapshot.value,
);
const cacheFailed = ref(false);
const conflict = ref<AvailabilityDraft | null>(null);
const form = ref<HTMLFormElement>();
const leaveDialog = ref<HTMLDialogElement>();
let resolveLeave: ((allow: boolean) => void) | undefined;

const restored = ref(false);
function warnUnload(event: BeforeUnloadEvent) {
  event.preventDefault();
  event.returnValue = true;
}
watch(hasUnsavedChanges, (dirty, _, cleanup) => {
  if (!dirty) {
    restored.value = false;
    return;
  }
  notice.value = "";
  window.addEventListener("beforeunload", warnUnload);
  cleanup(() => window.removeEventListener("beforeunload", warnUnload));
});
watch([snapshot, savedSnapshot], () => {
  if (!savedSnapshot.value || !draftKey || conflict.value) return;
  cacheFailed.value = !storeDraft(
    draftKey,
    hasUnsavedChanges.value ? snapshot.value : null,
  );
});

function finishLeave(allow: boolean) {
  const resolve = resolveLeave;
  resolveLeave = undefined;
  leaveDialog.value?.close();
  resolve?.(allow);
}
onBeforeRouteLeave((to) => {
  if (to.path === "/auth" && !user.value && !mockEnabled) {
    finishLeave(false);
    return true;
  }
  if (!hasUnsavedChanges.value) return true;
  if (saving.value || resolveLeave || !leaveDialog.value) return false;
  leaveDialog.value.showModal();
  return new Promise<boolean>((resolve) => {
    resolveLeave = resolve;
  });
});
onUnmounted(() => finishLeave(false));
function discard() {
  if (draftKey) storeDraft(draftKey, null);
  finishLeave(true);
}
async function saveAndLeave() {
  if (!form.value?.checkValidity() || issues.value.length) {
    finishLeave(false);
    form.value?.reportValidity();
    return;
  }
  const success = await submit();
  finishLeave(success);
}
const weeklyPresets = [
  {
    label: "工作日晚上",
    slots: [1, 2, 3, 4, 5].map((weekday) => ({
      weekday,
      start: "19:00",
      end: "21:30",
    })),
  },
  {
    label: "每日早晚",
    slots: [1, 2, 3, 4, 5, 6, 7].flatMap((weekday) => [
      { weekday, start: "09:00", end: "11:00" },
      { weekday, start: "19:00", end: "21:00" },
    ]),
  },
  {
    label: "周末强化",
    slots: [6, 7].flatMap((weekday) => [
      { weekday, start: "09:00", end: "12:00" },
      { weekday, start: "14:00", end: "17:00" },
    ]),
  },
] as const;

const presetDialog = ref<HTMLDialogElement>();
const selectedPreset = ref<(typeof weeklyPresets)[number]>();
const replacing = ref(false);
const undoSlots = ref<Schema["WeeklySlot"][]>();
const canAppend = computed(() =>
  weeklySlots.value.every(
    (slot) =>
      /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(slot.start) &&
      /^(?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)$/.test(slot.end) &&
      slot.start < slot.end,
  ),
);
function choosePreset(preset: (typeof weeklyPresets)[number]) {
  selectedPreset.value = preset;
  replacing.value = false;
  if (!weeklySlots.value.length) applyPreset(false);
  else presetDialog.value?.showModal();
}
function applyPreset(replace: boolean) {
  const preset = selectedPreset.value;
  if (!preset) return;
  const next = replace
    ? preset.slots.map((s) => ({ ...s }))
    : mergeWeeklySlots(weeklySlots.value, preset.slots);
  presetDialog.value?.close();
  if (JSON.stringify(next) === JSON.stringify(weeklySlots.value)) {
    notice.value = "这些时段已包含在当前安排中。";
    return;
  }
  undoSlots.value = weeklySlots.value;
  weeklySlots.value = next;
}
function undoPreset() {
  if (!undoSlots.value) return;
  weeklySlots.value = undoSlots.value;
  undoSlots.value = undefined;
}
// A later manual edit must never be silently discarded by template undo.
watch(
  weeklySlots,
  (value, old) => {
    if (value === old) undoSlots.value = undefined;
  },
  { deep: true, flush: "sync" },
);
function sortWeeklySlots() {
  weeklySlots.value = [...weeklySlots.value].sort(
    (a, b) => a.weekday - b.weekday || a.start.localeCompare(b.start),
  );
}

function toIsoMinutes(localValue: string) {
  if (!localValue) return "";
  if (/(?:[+-]\d{2}:\d{2}|Z)$/.test(localValue)) return localValue;
  const match = localValue.match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/);
  return match ? `${match[1]}:00+08:00` : localValue;
}

function defaultPlanningStartLocal() {
  const nextHour = new Date(Date.now() + 3600000);
  nextHour.setMinutes(0, 0, 0);
  return toLocalInput(nextHour.toISOString());
}

function toLocalInput(iso: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso.slice(0, 16);
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
    .format(date)
    .replace(" ", "T");
}

const draftPayload = computed<Schema["AvailabilityPutRequest"]>(() => ({
  revision: revision.value,
  timezone: timezone.value.trim() || "Asia/Shanghai",
  planningStartAt: toIsoMinutes(planningStartLocal.value),
  dailyLimitMinutes: Number(dailyLimitMinutes.value),
  weeklySlots: weeklySlots.value.map((slot) => ({
    weekday: Number(slot.weekday),
    start: slot.start,
    end: slot.end,
  })),
  dateOverrides: dateOverrides.value.map((item) => ({
    date: item.date,
    slots: item.slots.map((slot) => ({ start: slot.start, end: slot.end })),
    dailyLimitMinutes:
      item.dailyLimitMinutes === undefined ? null : item.dailyLimitMinutes,
  })),
}));

const issues = computed(() => validateAvailabilityDraft(draftPayload.value));

async function load() {
  if (mockEnabled) {
    savedSnapshot.value = snapshot.value;
    return;
  }
  if (loading.value || saving.value) return;
  if (
    hasUnsavedChanges.value &&
    !window.confirm("重新加载会放弃当前未保存的修改，确定继续？")
  )
    return;
  loading.value = true;
  error.value = "";
  try {
    const data = await getAvailability();
    revision.value = data.revision;
    timezone.value = data.timezone || "Asia/Shanghai";
    planningStartLocal.value =
      toLocalInput(data.planningStartAt) || defaultPlanningStartLocal();
    dailyLimitMinutes.value =
      data.dailyLimitMinutes > 0 ? data.dailyLimitMinutes : 180;
    weeklySlots.value = data.weeklySlots.map((slot) => ({ ...slot }));
    dateOverrides.value = data.dateOverrides.map((item) => ({
      date: item.date,
      dailyLimitMinutes: item.dailyLimitMinutes ?? null,
      slots: item.slots.map((slot) => ({ ...slot })),
    }));
    const initial = !savedSnapshot.value;
    savedSnapshot.value = snapshot.value;
    undoSlots.value = undefined;
    notice.value = "";
    if (!initial && draftKey) storeDraft(draftKey, null);
    const cached = initial && draftKey ? readDraft(draftKey) : null;
    if (cached) {
      if (cached.revision === revision.value) restoreDraft(cached);
      else conflict.value = cached;
    }
  } catch (cause) {
    error.value = formatUserError(cause, "无法读取可用学习时间。");
  } finally {
    loading.value = false;
  }
}

function restoreDraft(cached: AvailabilityDraft) {
  timezone.value = cached.timezone;
  planningStartLocal.value = cached.planningStartLocal;
  dailyLimitMinutes.value = cached.dailyLimitMinutes;
  weeklySlots.value = cached.weeklySlots;
  dateOverrides.value = cached.dateOverrides;
  restored.value = hasUnsavedChanges.value;
  conflict.value = null;
  if (!hasUnsavedChanges.value && draftKey) storeDraft(draftKey, null);
}
function discardOlderDraft() {
  if (!window.confirm("确定丢弃本标签页的旧草稿并使用服务器配置？")) return;
  cacheFailed.value = !storeDraft(draftKey, null);
  conflict.value = null;
}
onMounted(load);

function addWeeklySlot() {
  weeklySlots.value.push({ weekday: 1, start: "19:00", end: "21:00" });
}

function removeWeeklySlot(index: number) {
  weeklySlots.value.splice(index, 1);
}

function addOverride() {
  const today = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date());
  dateOverrides.value.push({
    date: today,
    slots: [],
    dailyLimitMinutes: null,
  });
}

function removeOverride(index: number) {
  dateOverrides.value.splice(index, 1);
}

function addOverrideSlot(overrideIndex: number) {
  dateOverrides.value[overrideIndex].slots.push({
    start: "09:00",
    end: "11:00",
  });
}

function removeOverrideSlot(overrideIndex: number, slotIndex: number) {
  dateOverrides.value[overrideIndex].slots.splice(slotIndex, 1);
}

async function submit(): Promise<boolean> {
  if (mockEnabled || loading.value || saving.value || issues.value.length)
    return false;
  saving.value = true;
  error.value = "";
  notice.value = "";
  impactReasons.value = [];
  affectedTaskCount.value = 0;
  try {
    const submitted = draftPayload.value;
    const submittedSnapshot = snapshot.value;
    const response = await saveAvailability(submitted);
    revision.value = response.availability.revision;
    savedSnapshot.value = JSON.stringify({
      ...JSON.parse(submittedSnapshot),
      revision: revision.value,
    });
    undoSlots.value = undefined;
    notice.value = hasUnsavedChanges.value
      ? "还有新的修改未保存。"
      : "可用时间已保存。";
    if (response.planImpact.reviewSuggested) {
      impactReasons.value = formatPlanImpactReasons(
        response.planImpact.reasons,
      );
      affectedTaskCount.value = response.planImpact.affectedTaskKeys.length;
    }
    return !hasUnsavedChanges.value;
  } catch (cause) {
    error.value = formatUserError(cause, "保存可用时间失败。");
    form.value?.closest("section")?.scrollIntoView({ block: "start" });
    return false;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="availability-title">
    <header class="ep-page-head">
      <div>
        <h1 id="availability-title">学习可用时间</h1>
      </div>
    </header>
    <p v-if="mockEnabled" class="ep-hint">本地演示模式</p>
    <p v-if="loading" role="status">正在加载可用时间配置…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }}
      <button v-if="!mockEnabled" type="button" @click="load">重新加载</button>
    </p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-else-if="restored" class="ep-banner" role="status">
      已恢复本标签页的未保存修改，请核对后保存。
    </p>
    <div v-if="conflict" class="ep-banner" role="alert">
      服务器配置已有更新。下方为最新配置，恢复旧草稿后仍需手动保存才会覆盖它。
      <div class="ep-actions">
        <button type="button" @click="restoreDraft(conflict)">
          恢复旧草稿
        </button>
        <button type="button" @click="discardOlderDraft">使用服务器配置</button>
      </div>
    </div>
    <div
      v-if="impactReasons.length || affectedTaskCount > 0"
      class="ep-card ep-fields"
      role="status"
    >
      <div class="ep-card-head">
        <strong
          >建议检查或重规划当前计划（受影响任务
          {{ affectedTaskCount }} 项）：</strong
        >
        <RouterLink class="ep-button tone-teal" :to="planLink"
          >前往复习计划</RouterLink
        >
      </div>
      <ul v-if="impactReasons.length" class="ep-list">
        <li v-for="reason in impactReasons" :key="reason">{{ reason }}</li>
      </ul>
    </div>

    <dialog
      class="ep-dialog time-dialog"
      ref="leaveDialog"
      aria-labelledby="leave-title"
      @cancel.prevent="!saving && finishLeave(false)"
    >
      <h2 id="leave-title">还有未保存的修改</h2>
      <p>离开前要保存可用时间吗？放弃修改将恢复上次保存的配置。</p>
      <p v-if="issues.length" class="ep-error">{{ issues[0] }}</p>
      <div class="ep-actions">
        <button
          type="button"
          autofocus
          :disabled="saving"
          @click="finishLeave(false)"
        >
          继续编辑
        </button>
        <button
          type="button"
          class="tone-danger"
          :disabled="saving"
          @click="discard"
        >
          放弃修改
        </button>
        <button
          v-if="!mockEnabled"
          type="button"
          class="primary"
          :disabled="saving || !!issues.length"
          @click="saveAndLeave"
        >
          {{ saving ? "保存中…" : "保存并离开" }}
        </button>
      </div>
    </dialog>
    <dialog
      class="ep-dialog time-dialog"
      ref="presetDialog"
      aria-labelledby="preset-title"
    >
      <h2 id="preset-title">
        {{
          replacing
            ? "确认替换全部每周时段？"
            : "应用「" + selectedPreset?.label + "」"
        }}
      </h2>
      <p v-if="replacing">
        现有 {{ weeklySlots.length }} 个每周时段将被「{{
          selectedPreset?.label
        }}」替换。特殊日期设置不变。
      </p>
      <p v-else-if="canAppend">
        已有
        {{ weeklySlots.length }}
        个每周时段。追加会保留原有安排，自动合并重叠时间。
      </p>
      <p v-else class="ep-error">请先补全每周时段的起止时间，再追加模板。</p>
      <div class="ep-actions">
        <button type="button" autofocus @click="presetDialog?.close()">
          取消
        </button>
        <button
          type="button"
          class="tone-danger"
          @click="replacing ? applyPreset(true) : (replacing = true)"
        >
          {{ replacing ? "确认替换" : "替换全部…" }}
        </button>
        <button
          v-if="!replacing"
          type="button"
          class="primary"
          :disabled="!canAppend"
          @click="applyPreset(false)"
        >
          追加时段
        </button>
      </div>
    </dialog>
    <form
      v-if="savedSnapshot"
      ref="form"
      :inert="loading || saving || !!conflict"
      class="ep-card ep-fields"
      @submit.prevent="submit"
    >
      <div class="ep-grid">
        <label
          >时区<input v-model="timezone" placeholder="Asia/Shanghai" required
        /></label>
        <label
          >规划起点（北京时间）<input
            v-model="planningStartLocal"
            type="datetime-local"
            required
        /></label>
        <label
          >默认每日学习上限（分钟，15–720）<input
            v-model.number="dailyLimitMinutes"
            type="number"
            min="15"
            max="720"
            required
        /></label>
      </div>

      <div class="availability-section">
        <div class="ep-card-head availability-section-head">
          <div class="ep-row">
            <h2>每周常规时段</h2>
            <span class="ep-badge"
              >覆盖 {{ weeklySummary.days }} 天 · 共 {{ weeklySummary.hours }}h
              / 周</span
            >
          </div>
          <div class="ep-actions availability-presets">
            <button
              v-for="preset in weeklyPresets"
              :key="preset.label"
              type="button"
              class="ep-btn-sm tone-indigo"
              @click="choosePreset(preset)"
            >
              {{ preset.label }}
            </button>
            <button
              v-if="weeklySlots.length > 1"
              type="button"
              class="ep-btn-sm"
              @click="sortWeeklySlots"
            >
              按星期排序
            </button>
          </div>
        </div>
        <p
          v-if="!mockEnabled && !loading && !hasSlots"
          class="ep-banner"
          role="status"
        >
          当前没有可排程的时段。请选择上方预设，或添加每周时段、特殊日期时段后保存。
        </p>
        <ul v-if="weeklySlots.length" class="ep-list slot-list">
          <li
            v-for="(slot, index) in weeklySlots"
            :key="index"
            class="ep-actions slot-row"
          >
            <AppSelect
              v-model="slot.weekday"
              class="slot-weekday-select"
              :options="weekdayOptions"
              aria-label="星期"
            />
            <input v-model="slot.start" type="time" class="ep-control" />
            <span class="slot-sep">至</span>
            <input
              v-model="slot.end"
              class="ep-control"
              placeholder="HH:mm 或 24:00"
            />
            <button
              type="button"
              class="ep-btn-sm tone-danger slot-remove"
              @click="removeWeeklySlot(index)"
            >
              删除
            </button>
          </li>
        </ul>
        <p v-else class="ep-empty">暂无每周时段</p>
        <div class="availability-section-action">
          <button type="button" class="tone-teal" @click="addWeeklySlot">
            + 添加每周时段
          </button>
        </div>
      </div>

      <div class="availability-section">
        <div class="availability-section-head">
          <h2>特殊日期覆盖</h2>
        </div>
        <ul v-if="dateOverrides.length" class="ep-list override-list">
          <li
            v-for="(override, oIndex) in dateOverrides"
            :key="oIndex"
            class="override-card ep-fields"
          >
            <div class="ep-actions override-head">
              <label
                >日期<input
                  v-model="override.date"
                  type="date"
                  class="ep-control"
              /></label>
              <label
                >当日上限（留空继承默认）<input
                  :value="override.dailyLimitMinutes ?? ''"
                  type="number"
                  min="15"
                  max="720"
                  class="ep-control"
                  @input="
                    override.dailyLimitMinutes = (
                      $event.target as HTMLInputElement
                    ).value
                      ? Number(($event.target as HTMLInputElement).value)
                      : null
                  "
              /></label>
              <button
                type="button"
                class="ep-btn-sm tone-danger slot-remove"
                @click="removeOverride(oIndex)"
              >
                删除覆盖日
              </button>
            </div>
            <ul v-if="override.slots.length" class="ep-list slot-list">
              <li
                v-for="(slot, sIndex) in override.slots"
                :key="sIndex"
                class="ep-actions slot-row"
              >
                <input v-model="slot.start" type="time" class="ep-control" />
                <span class="slot-sep">至</span>
                <input
                  v-model="slot.end"
                  class="ep-control"
                  placeholder="HH:mm 或 24:00"
                />
                <button
                  type="button"
                  class="ep-btn-sm tone-danger slot-remove"
                  @click="removeOverrideSlot(oIndex, sIndex)"
                >
                  移除时段
                </button>
              </li>
            </ul>
            <div class="availability-section-action">
              <button
                type="button"
                class="tone-teal"
                @click="addOverrideSlot(oIndex)"
              >
                + 为该日添加时段
              </button>
            </div>
          </li>
        </ul>
        <div class="availability-section-action">
          <button type="button" class="tone-indigo" @click="addOverride">
            + 添加特殊日期覆盖
          </button>
        </div>
      </div>

      <ul v-if="issues.length" class="ep-error" role="alert">
        <li v-for="issue in issues" :key="issue">{{ issue }}</li>
      </ul>

      <div class="ep-actions availability-footer">
        <span v-if="cacheFailed" class="ep-error" role="alert"
          >无法更新本地草稿，请保存后再离开。</span
        >
        <button v-if="undoSlots" type="button" @click="undoPreset">
          撤销模板
        </button>
        <button
          class="primary"
          type="submit"
          :disabled="mockEnabled || saving || loading || issues.length > 0"
        >
          {{ saving ? "正在保存…" : "保存可用时间" }}
        </button>
        <RouterLink
          v-if="
            !mockEnabled &&
            !loading &&
            !saving &&
            hasSlots &&
            revision &&
            !hasUnsavedChanges
          "
          class="ep-button"
          :to="returnLink.to"
          >{{ returnLink.label }}</RouterLink
        >
        <span
          v-if="hasUnsavedChanges"
          class="ep-badge"
          data-state="pending"
          role="status"
          >有未保存修改</span
        >
      </div>
    </form>
  </section>
</template>

<style scoped>
section {
  scroll-margin-top: 150px;
}
.availability-section {
  display: grid;
  gap: 14px;
  padding-top: 18px;
  border-top: 1px solid var(--line-soft);
}
.availability-section-head p {
  margin: 4px 0 0;
  font-size: var(--text-ui);
}
.slot-list,
.override-list {
  margin: 0;
  gap: 10px;
}
.slot-row {
  padding: 12px 0;
  gap: 12px;
  border-bottom: 1px solid var(--line-soft);
  font-variant-numeric: tabular-nums;
}
.slot-weekday-select {
  width: 112px;
  min-width: 112px;
}
.slot-sep {
  color: var(--muted);
  font-size: var(--text-ui);
}
.slot-remove {
  margin-inline-start: auto;
}
.override-card {
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-control);
  background: var(--surface-alt);
}
.override-card .slot-row {
  background: var(--surface);
}
.override-head {
  align-items: flex-end;
  gap: var(--space-3);
}
.availability-section-action {
  display: flex;
  padding-top: 2px;
}
.time-dialog {
  padding: var(--space-6);
}
.time-dialog p {
  margin: 14px 0 22px;
  line-height: 1.7;
}
.time-dialog .ep-actions {
  justify-content: flex-end;
}
.availability-footer {
  position: sticky;
  bottom: 0;
  z-index: 3;
  background: var(--surface);
  padding-block: 12px;
  box-shadow: 0 -8px 16px -16px var(--muted);
  border-top: 1px solid var(--line-soft);
}
.slot-row:focus-within {
  border-bottom-color: var(--accent);
}
.slot-row:last-child {
  padding-bottom: 4px;
  border: 0;
}
</style>
