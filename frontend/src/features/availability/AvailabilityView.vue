<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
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
  query: { planCourse: route.query.planCourse, panel: route.query.panel },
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
    total: duration(minutes) === "—" ? "0 小时" : duration(minutes),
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

const weeklyList = ref<HTMLElement>();
const overrideList = ref<HTMLElement>();

function addWeeklySlot() {
  const free = weekdayNames.findIndex(
    (_, idx) => !weeklySlots.value.some((slot) => slot.weekday === idx + 1),
  );
  weeklySlots.value.push({
    weekday: free < 0 ? 1 : free + 1,
    start: "19:00",
    end: "21:00",
  });
  void nextTick(() =>
    weeklyList.value?.lastElementChild?.scrollIntoView({ block: "nearest" }),
  );
}

function removeWeeklySlot(index: number) {
  weeklySlots.value.splice(index, 1);
}

function addOverride() {
  const date = new Date(
    new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(
      new Date(),
    ),
  );
  while (
    dateOverrides.value.some(
      (item) => item.date === date.toISOString().slice(0, 10),
    )
  )
    date.setUTCDate(date.getUTCDate() + 1);
  const today = date.toISOString().slice(0, 10);
  dateOverrides.value.push({
    date: today,
    slots: [],
    dailyLimitMinutes: null,
  });
  void nextTick(() =>
    overrideList.value?.lastElementChild?.scrollIntoView({ block: "nearest" }),
  );
}

function removeOverride(index: number) {
  dateOverrides.value.splice(index, 1);
}

function addOverrideSlot(overrideIndex: number) {
  dateOverrides.value[overrideIndex].slots.push({
    start: "09:00",
    end: "11:00",
  });
  void nextTick(() =>
    overrideList.value?.children[
      overrideIndex
    ]?.lastElementChild?.scrollIntoView({ block: "nearest" }),
  );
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
    if (impactReasons.value.length || affectedTaskCount.value)
      form.value?.closest("section")?.scrollIntoView({ block: "start" });
    return !hasUnsavedChanges.value;
  } catch (cause) {
    error.value = formatUserError(cause, "保存可用时间失败。");
    form.value?.closest("section")?.scrollIntoView({ block: "start" });
    return false;
  } finally {
    saving.value = false;
  }
}
import {
  Calendar,
  Clock,
  Delete,
  Plus,
  RefreshLeft,
  Sort,
  ArrowDown,
} from "@element-plus/icons-vue";
import TimeChoice from "./TimeChoice.vue";
import { duration, type Step } from "./timeOptions";
const step = ref<Step>(15);
const planningDay = computed({
  get: () => planningStartLocal.value.split("T")[0],
  set: (day: string) => {
    planningStartLocal.value = day + "T" + planningTime.value;
  },
});
const planningTime = computed({
  get: (): string =>
    planningStartLocal.value.split("T")[1]?.slice(0, 5) || "00:00",
  set: (time: string) => {
    planningStartLocal.value = planningDay.value + "T" + time;
  },
});
const zoneOptions = computed(() => {
  const zones = Intl.supportedValuesOf?.("timeZone") ?? [];
  return [...new Set(["Asia/Shanghai", "UTC", timezone.value, ...zones])]
    .filter(Boolean)
    .map((value) => ({
      value,
      label: value === "Asia/Shanghai" ? "北京时间 (UTC+8)" : value,
    }));
});
const resetDialog = ref<HTMLDialogElement>();
function resetChanges() {
  if (!savedSnapshot.value) return;
  restoreDraft(JSON.parse(savedSnapshot.value) as AvailabilityDraft);
  undoSlots.value = undefined;
  error.value = "";
  notice.value = "";
  resetDialog.value?.close();
}
function changeLimit(delta: number) {
  dailyLimitMinutes.value = Math.min(
    720,
    Math.max(15, Number(dailyLimitMinutes.value) + delta),
  );
}
function usePreset(event: Event) {
  const select = event.target as HTMLSelectElement;
  const preset = weeklyPresets[select.selectedIndex - 1];
  select.selectedIndex = 0;
  if (preset) choosePreset(preset);
}
</script>

<template>
  <section aria-labelledby="availability-title">
    <nav class="crumb" aria-label="面包屑">
      <RouterLink to="/settings">设置中心</RouterLink><span>/</span
      ><span aria-current="page">学习可用时间</span>
    </nav>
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
    <dialog
      class="ep-dialog time-dialog"
      ref="resetDialog"
      aria-labelledby="reset-title"
    >
      <h2 id="reset-title">重置本次修改？</h2>
      <p>将恢复上次保存的学习时间，未保存的修改会被清除。</p>
      <div class="ep-actions">
        <button type="button" autofocus @click="resetDialog?.close()">
          继续编辑</button
        ><button type="button" class="primary" @click="resetChanges">
          确认重置
        </button>
      </div>
    </dialog>
    <form
      v-if="savedSnapshot"
      ref="form"
      :inert="loading || saving || !!conflict"
      class="availability-form"
      @submit.prevent="submit"
    >
      <section class="ep-card basics" aria-label="规划设置">
        <div class="field zone">
          <span>时区</span
          ><AppSelect
            v-model="timezone"
            :options="zoneOptions"
            aria-label="时区"
          />
        </div>
        <div class="field start">
          <span
            >规划起点<small v-if="timezone !== 'Asia/Shanghai'"
              >（北京时间）</small
            ></span
          >
          <div class="start-pair">
            <input
              type="date"
              class="ep-control"
              aria-label="规划起点日期（北京时间）"
              required
              v-model="planningDay"
            /><TimeChoice
              label="规划起点时间（北京时间）"
              :step="step"
              v-model="planningTime"
            />
          </div>
        </div>
        <div class="field">
          <span>每日学习上限</span>
          <div class="limit">
            <button
              type="button"
              aria-label="减少15分钟"
              :disabled="Number(dailyLimitMinutes) <= 15"
              @click="changeLimit(-15)"
            >
              −</button
            ><input
              v-model.number="dailyLimitMinutes"
              type="number"
              min="15"
              max="720"
              required
              aria-label="每日学习上限（分钟）"
            /><span>分钟</span
            ><button
              type="button"
              aria-label="增加15分钟"
              :disabled="Number(dailyLimitMinutes) >= 720"
              @click="changeLimit(15)"
            >
              +
            </button>
          </div>
        </div>
      </section>
      <section class="ep-card weekly">
        <header class="bar">
          <div class="ep-actions">
            <h2><Clock class="ep-icon" />每周常规时段</h2>
            <span class="summary"
              >{{ weeklySummary.days }} 天 · 每周
              {{ weeklySummary.total }}</span
            >
          </div>
          <div class="ep-actions">
            <div class="preset">
              <select
                aria-label="快捷模板"
                class="ep-control"
                @change="usePreset"
              >
                <option disabled selected>快捷模板</option>
                <option v-for="p in weeklyPresets" :key="p.label">
                  {{ p.label }}
                </option></select
              ><ArrowDown class="ep-icon" />
            </div>
            <button
              type="button"
              :disabled="weeklySlots.length < 2"
              @click="sortWeeklySlots"
            >
              <Sort class="ep-icon" />按星期排序
            </button>
          </div>
        </header>
        <div
          v-if="weeklySlots.length"
          ref="weeklyList"
          class="slots ep-scroll-list"
        >
          <div class="slot-row headings" aria-hidden="true">
            <span>星期</span><span>开始时间</span><span /><span>结束时间</span
            ><span>时长</span>
          </div>
          <div
            v-for="(slot, index) in weeklySlots"
            :key="index"
            class="slot-row"
          >
            <AppSelect
              v-model="slot.weekday"
              :options="weekdayOptions"
              :aria-label="'时段' + (index + 1) + '星期'"
            />
            <TimeChoice
              :label="'时段' + (index + 1) + '开始时间'"
              :step="step"
              v-model="slot.start"
            />
            <span class="sep">至</span>
            <TimeChoice
              :label="'时段' + (index + 1) + '结束时间'"
              :step="step"
              end
              v-model="slot.end"
            />
            <span class="duration">{{
              duration(
                parseSlotMinutes(slot.end) - parseSlotMinutes(slot.start),
              )
            }}</span>
            <button
              type="button"
              class="remove"
              :aria-label="'删除每周时段' + (index + 1)"
              @click="removeWeeklySlot(index)"
            >
              <Delete class="ep-icon" />
            </button>
          </div>
        </div>
        <p v-else class="ep-muted">
          {{
            hasSlots
              ? "仅使用特殊日期安排。"
              : "暂无可用时段，请添加时段或选择快捷模板。"
          }}
        </p>
        <div class="bar weekly-actions">
          <div class="ep-actions">
            <button type="button" class="text-action" @click="addWeeklySlot">
              <Plus class="ep-icon" />添加时段
            </button>
            <button v-if="undoSlots" type="button" @click="undoPreset">
              撤销模板
            </button>
          </div>
          <div class="ep-actions">
            时间间隔
            <div class="steps" role="group" aria-label="时间间隔">
              <button
                v-for="n in [15, 30] as const"
                :key="n"
                type="button"
                :aria-pressed="step === n"
                @click="step = n"
              >
                {{ n }} 分钟
              </button>
            </div>
          </div>
        </div>
      </section>
      <section class="ep-card overrides">
        <header class="bar">
          <div>
            <h2><Calendar class="ep-icon" />特殊日期</h2>
            <p>特殊日期的安排将替代当天的常规时段。</p>
          </div>
          <button type="button" class="outline" @click="addOverride">
            <Plus class="ep-icon" />添加特殊日期
          </button>
        </header>
        <div
          v-if="dateOverrides.length"
          ref="overrideList"
          class="ep-scroll-list"
        >
          <div v-for="(day, i) in dateOverrides" :key="i" class="exception">
            <div class="exception-head">
              <input
                type="date"
                class="ep-control"
                :aria-label="'特殊日期' + (i + 1)"
                v-model="day.date"
                required
              />
              <span v-if="!day.slots.length" class="rest">全天休息</span>
              <button
                class="text-action"
                type="button"
                :disabled="day.slots.length >= 12"
                @click="addOverrideSlot(i)"
              >
                <Plus class="ep-icon" />添加时段
              </button>
              <label
                >当日上限<input
                  type="number"
                  class="ep-control"
                  placeholder="沿用默认"
                  min="15"
                  max="720"
                  :value="day.dailyLimitMinutes ?? ''"
                  @input="
                    day.dailyLimitMinutes = Number.isNaN(
                      ($event.target as HTMLInputElement).valueAsNumber,
                    )
                      ? null
                      : ($event.target as HTMLInputElement).valueAsNumber
                  "
                />分钟</label
              >
              <button
                type="button"
                class="remove"
                :aria-label="'删除特殊日期' + (i + 1)"
                @click="removeOverride(i)"
              >
                <Delete class="ep-icon" />
              </button>
            </div>
            <div
              class="slot-row special"
              v-for="(slot, j) in day.slots"
              :key="j"
            >
              <span class="slot-index">时段 {{ j + 1 }}</span>
              <TimeChoice
                v-model="slot.start"
                :step="step"
                :label="day.date + '时段' + (j + 1) + '开始时间'"
              /><span class="sep">至</span>
              <TimeChoice
                v-model="slot.end"
                :step="step"
                end
                :label="day.date + '时段' + (j + 1) + '结束时间'"
              />
              <span class="duration">{{
                duration(
                  parseSlotMinutes(slot.end) - parseSlotMinutes(slot.start),
                )
              }}</span>
              <button
                type="button"
                class="remove"
                :aria-label="'删除' + day.date + '时段' + (j + 1)"
                @click="removeOverrideSlot(i, j)"
              >
                <Delete class="ep-icon" />
              </button>
            </div>
          </div>
        </div>
      </section>
      <ul v-if="issues.length" class="ep-error ep-scroll-list" role="alert">
        <li v-for="issue in issues" :key="issue">{{ issue }}</li>
      </ul>
      <p v-if="cacheFailed" class="ep-error" role="alert">
        无法更新本地草稿，请保存后再离开。
      </p>
      <footer class="ep-card bar availability-footer">
        <div class="ep-actions">
          <span
            role="status"
            class="save-state"
            :class="{ dirty: hasUnsavedChanges }"
            >{{
              saving
                ? "正在保存…"
                : hasUnsavedChanges
                  ? "有未保存的修改"
                  : revision
                    ? "已保存"
                    : "尚未保存"
            }}</span
          >
          <button
            type="button"
            class="text-action"
            :disabled="!hasUnsavedChanges"
            @click="resetDialog?.showModal()"
          >
            <RefreshLeft class="ep-icon" />重置
          </button>
        </div>
        <div class="ep-actions">
          <RouterLink
            v-if="!mockEnabled"
            class="ep-button"
            :to="returnLink.to"
            >{{ returnLink.label }}</RouterLink
          >
          <button
            type="submit"
            class="primary"
            :disabled="
              mockEnabled ||
              saving ||
              loading ||
              !!issues.length ||
              (!hasUnsavedChanges && !!revision)
            "
          >
            {{ saving ? "正在保存…" : "保存可用时间" }}
          </button>
        </div>
      </footer>
    </form>
  </section>
</template>
<style scoped>
.time-dialog {
  padding: 24px;
}
.time-dialog p {
  margin: 14px 0 22px;
  line-height: 1.7;
}
.time-dialog .ep-actions {
  justify-content: flex-end;
}
.crumb {
  font-size: 13px;
  display: flex;
  gap: 10px;
  color: var(--muted);
  margin-bottom: 10px;
}
.availability-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  container-type: inline-size;
  padding-bottom: 20px;
}
.availability-form .ep-card {
  margin: 0;
  padding: 22px 24px;
}
.basics {
  display: grid;
  grid-template-columns: minmax(168px, 1fr) minmax(290px, 1.5fr) auto;
  align-items: end;
  gap: 22px;
}
.field {
  display: grid;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  min-width: 0;
}
.start-pair {
  display: grid;
  grid-template-columns: minmax(146px, 1.25fr) minmax(108px, 1fr);
  gap: 8px;
}
.start-pair input {
  width: 100%;
}
.limit,
.steps,
.bar,
h2,
.exception-head,
.exception-head label,
.save-state {
  display: flex;
  align-items: center;
}
.limit,
.steps {
  border: 1px solid var(--input-line);
  border-radius: 8px;
  overflow: hidden;
  background: var(--surface);
}
.limit input {
  appearance: textfield;
  width: 54px;
  background: none;
  border: none;
  color: inherit;
  text-align: center;
  font: inherit;
}
.limit input::-webkit-inner-spin-button {
  appearance: none;
}
.limit span {
  padding-right: 10px;
  font-weight: 400;
  color: var(--muted);
}
.limit button,
.steps button {
  border: 0;
  border-radius: 0;
  min-height: 36px;
  box-shadow: none;
  padding: 5px 14px;
}
.limit button {
  font-size: 18px;
  padding-inline: 12px;
  border-right: 1px solid var(--line);
}
.limit button:last-child {
  margin-left: auto;
  border-left: 1px solid var(--line);
  border-right: none;
}
.steps button[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  box-shadow: inset 0 0 0 1px var(--accent);
  border-radius: 7px;
}
.bar {
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 14px;
  font-size: 14px;
}
h2 {
  font-size: 18px;
  gap: 10px;
  margin: 0;
}
h2 .ep-icon {
  width: 21px;
  height: 21px;
}
.summary,
.rest {
  font-size: 13px;
  padding: 5px 10px;
  border-radius: 6px;
  white-space: nowrap;
}
.summary {
  background: var(--soft);
  color: var(--accent);
  margin-left: 6px;
}
.rest {
  background: var(--surface-alt);
  color: var(--muted);
}
.preset {
  position: relative;
}
.preset select {
  appearance: none;
  padding-right: 32px;
  cursor: pointer;
}
.preset svg {
  position: absolute;
  right: 10px;
  top: 50%;
  width: 13px;
  transform: translateY(-50%);
  pointer-events: none;
}
.slots {
  margin-top: 18px;
}
.slot-row {
  display: grid;
  grid-template-columns:
    minmax(100px, 0.85fr) minmax(112px, 1fr) 26px minmax(112px, 1fr)
    minmax(90px, 1fr) 38px;
  gap: clamp(8px, 2cqw, 32px);
  align-items: center;
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-soft);
  font-size: 14px;
}
.headings {
  background: var(--surface-alt);
  font-size: 13px;
  color: var(--muted);
  font-weight: 600;
  padding-block: 10px;
  border-radius: 7px;
}
.duration,
.headings span:nth-child(5),
.sep {
  text-align: center;
}
.slot-row :deep(.ep-select) {
  min-width: 0;
  width: 100%;
}
.sep,
.duration,
.slot-index {
  color: var(--muted);
}
.weekly-actions {
  margin-top: 14px;
}
.availability-form .text-action,
.availability-form .remove {
  border: 0;
  box-shadow: none;
  background: transparent;
  padding-inline: 6px;
  color: var(--accent);
}
.availability-form .remove {
  width: 36px;
  color: var(--muted);
}
.availability-form .remove:hover {
  background: var(--danger-soft);
  color: var(--danger);
}
.availability-form .text-action:hover {
  background: var(--surface-alt);
}
.availability-form .outline {
  border-color: var(--accent);
  color: var(--accent);
}
.overrides p {
  margin: 6px 0 0 31px;
  color: var(--muted);
  font-size: 13px;
}
.exception {
  margin-top: 18px;
  border-top: 1px solid var(--line-soft);
  padding-top: 16px;
}
.exception-head {
  gap: 16px;
  flex-wrap: wrap;
  padding-inline: 14px;
  font-size: 14px;
}
.exception-head label {
  margin-left: auto;
  gap: 8px;
}
.exception-head label input {
  width: 114px;
}
.special {
  border-bottom: 0;
  padding-bottom: 0;
}
.availability-form .availability-footer {
  padding-block: 16px;
}
.save-state {
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
  margin-right: 12px;
}
.save-state:before {
  content: "";
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #169b77;
}
.save-state.dirty:before {
  background: #e99a13;
}
@container (min-width:1140px) {
  .field {
    grid-template-columns: auto 1fr;
    align-items: center;
    gap: 12px;
  }
  .basics {
    grid-template-columns: 1fr 1.55fr auto;
  }
  .field + .field {
    border-left: 1px solid var(--line);
    padding-left: 18px;
  }
}
@container (max-width:800px) {
  .basics {
    grid-template-columns: 1fr auto;
    gap: 14px;
  }
  .start {
    order: 3;
    grid-column: 1/-1;
  }
  .slot-row {
    gap: 8px;
    padding-inline: 4px;
    grid-template-columns:
      minmax(75px, 1fr) minmax(108px, 1.3fr) 16px minmax(108px, 1.3fr)
      minmax(68px, 1fr) 34px;
  }
  .exception-head {
    gap: 8px;
    padding: 0;
  }
  .exception-head label {
    order: 5;
    width: 100%;
    margin-left: 0;
  }
  .exception-head .remove {
    margin-left: auto;
  }
}
@container (max-width:570px) {
  .availability-form .ep-card {
    padding: 16px 12px;
  }
  .basics {
    grid-template-columns: 1fr;
  }
  .start {
    order: 0;
  }
  .limit {
    justify-self: start;
  }
  .headings {
    display: none;
  }
  .slot-row:not(.headings) {
    grid-template-columns: minmax(100px, 1fr) 16px minmax(100px, 1fr);
    gap: 8px;
    padding-inline: 0;
  }
  .slot-row > :first-child {
    grid-area: 1/1;
  }
  .slot-row .remove {
    grid-area: 1/3;
    justify-self: end;
  }
  .slot-row .duration {
    grid-area: 1/2/2/4;
    margin-right: 36px;
    font-size: 12px;
  }
  .start-pair {
    grid-template-columns: minmax(124px, 1.35fr) minmax(100px, 1fr);
  }
  .start-pair input {
    padding-inline: 4px;
  }
  .overrides p {
    margin-left: 0;
  }
  .exception-head {
    display: grid;
    grid-template-columns: 1fr auto;
  }
  .exception-head label {
    grid-column: 1/-1;
  }
  .exception-head .remove {
    grid-area: 1/2;
  }
  .exception-head .text-action {
    grid-column: 2;
  }
  .availability-footer > .ep-actions:last-child {
    width: 100%;
  }
  .availability-footer > .ep-actions:last-child > * {
    flex: 1;
    padding-inline: 5px;
  }
}
</style>
