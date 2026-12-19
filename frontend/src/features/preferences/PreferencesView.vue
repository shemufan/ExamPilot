<script setup lang="ts">
import { onBeforeRouteLeave } from "vue-router";
import { Close, Check, Right } from "@element-plus/icons-vue";
import {
  computed,
  onMounted,
  onBeforeUnmount,
  ref,
  watch,
  watchEffect,
} from "vue";
import { mockEnabled } from "../../api";
import { getAvailability } from "../availability/data";
import AppSelect from "../../components/AppSelect.vue";
import {
  defaults,
  studyModes,
  usePreferences,
  type LocalPreferences,
} from "../../workspace/preferences";
import { useSession } from "../../workspace/session";
import { showToast } from "../../workspace/toast";

import { reviewOptions, saveOptions } from "../assessment/memory";
const options = ref({ ...reviewOptions.value });
watch(reviewOptions, (value) => {
  options.value = { ...value };
});
const props = defineProps<{ embedded?: boolean }>();
const emit = defineEmits<{ close: [] }>();
const { user } = useSession();
const {
  preferences,
  syncing,
  saving,
  syncError,
  update,
  syncPreferences,
  savePreferencesRemote,
} = usePreferences();
const draft = ref({ ...preferences.value });
const baseline = ref({ ...preferences.value });
const saved = ref(false);
function changedFields() {
  return Object.fromEntries(
    (Object.keys(draft.value) as (keyof LocalPreferences)[])
      .filter((key) => draft.value[key] !== baseline.value[key])
      .map((key) => [key, draft.value[key]]),
  ) as Partial<LocalPreferences>;
}
watch(preferences, (next) => {
  const edits = changedFields();
  baseline.value = { ...next };
  draft.value = { ...next, ...edits };
});
onMounted(() => {
  if (!mockEnabled && user.value) {
    void syncPreferences().catch(() => {
      /* 错误显示在表单顶部 */
    });
  }
});
const modeOptions = (["focus", "fragment", "sprint"] as const).map((value) => ({
  value,
  label: studyModes[value].label,
}));
const themeOptions = [
  { value: "blue", label: "学习蓝" },
  { value: "teal", label: "沉静青" },
  { value: "orange", label: "暖橙" },
] as const;
const appearanceOptions = [
  { value: "light", label: "浅色" },
  { value: "dark", label: "夜间" },
  { value: "system", label: "跟随系统" },
] as const;
const dirty = computed(
  () =>
    Object.keys(changedFields()).length > 0 ||
    JSON.stringify(options.value) !== JSON.stringify(reviewOptions.value),
);
const leaveDialog = ref<HTMLDialogElement>();
const form = ref<HTMLFormElement>();
let resolveLeave: ((ok: boolean) => void) | undefined;
function resolveChoice(ok: boolean) {
  leaveDialog.value?.close();
  resolveLeave?.(ok);
  resolveLeave = undefined;
}
onBeforeRouteLeave((to) => {
  if (to.path === "/auth" && !user.value) return true;
  if (saving.value || resolveLeave) return false;
  if (!dirty.value) return true;
  return new Promise<boolean>((resolve) => {
    resolveLeave = resolve;
    leaveDialog.value?.showModal();
  });
});
function beforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) {
    event.preventDefault();
    event.returnValue = true;
  }
}
onMounted(() => window.addEventListener("beforeunload", beforeUnload));
onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", beforeUnload);
  resolveChoice(false);
});
async function saveAndLeave() {
  if (!form.value?.checkValidity()) {
    resolveChoice(false);
    form.value?.reportValidity();
    return;
  }
  await save();
  if (saved.value) resolveChoice(true);
}
async function save() {
  const payload = changedFields();

  if (!mockEnabled && user.value) {
    try {
      const result = await savePreferencesRemote(payload);
      if (!result) return;
      saveOptions(options.value);
      showToast("偏好设置已保存");
      if (props.embedded) emit("close");
      else saved.value = true;
    } catch {
      /* syncError 已展示服务端错误或版本冲突提示 */
    }
    return;
  }

  update(payload);
  saveOptions(options.value);
  showToast("偏好设置已保存");
  if (props.embedded) emit("close");
  else saved.value = true;
}

const weekly = ref("");
onMounted(async () => {
  if (mockEnabled || !user.value) return;
  try {
    const { weeklySlots } = await getAvailability();
    const minutes = (v: string) =>
      Number(v.slice(0, 2)) * 60 + Number(v.slice(3));
    const total = weeklySlots.reduce(
      (sum, t) => sum + minutes(t.end) - minutes(t.start),
      0,
    );
    weekly.value = "每周 " + Number((total / 60).toFixed(2)) + " 小时";
  } catch {
    weekly.value = "暂无法读取";
  }
});
function preview({ theme, appearance }: LocalPreferences) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.appearance = appearance;
}
watchEffect(() => preview(draft.value), { flush: "post" });
onBeforeUnmount(() => preview(preferences.value));
watch(
  draft,
  () => {
    saved.value = false;
  },
  { deep: true, flush: "sync" },
);
function resetDefaults() {
  draft.value = { ...defaults };
}
function adjust(days: number) {
  draft.value.sprintDays = Math.min(
    30,
    Math.max(1, Number(draft.value.sprintDays) + days),
  );
}
</script>
<template>
  <div class="prefs">
    <nav v-if="!embedded" class="ep-breadcrumb" aria-label="面包屑">
      <RouterLink to="/settings">设置中心</RouterLink>
      <span aria-hidden="true">/</span>
      <strong aria-current="page">偏好设置</strong>
    </nav>
    <dialog
      ref="leaveDialog"
      class="ep-dialog"
      aria-labelledby="preference-leave-title"
      @cancel.prevent="!saving && resolveChoice(false)"
    >
      <header class="ep-dialog-header">
        <h2 id="preference-leave-title">要保存偏好设置吗？</h2>
        <p>未保存的更改会在离开后丢弃。</p>
      </header>
      <p v-if="syncError" class="ep-error" role="alert">{{ syncError }}</p>
      <footer class="ep-dialog-actions">
        <button type="button" :disabled="saving" @click="resolveChoice(false)">
          取消
        </button>
        <button
          type="button"
          class="tone-danger"
          :disabled="saving"
          @click="resolveChoice(true)"
        >
          放弃修改
        </button>
        <button
          type="button"
          class="primary"
          :disabled="saving || syncing"
          @click="saveAndLeave"
        >
          {{ saving ? "保存中…" : "保存并继续" }}
        </button>
      </footer>
    </dialog>
    <form ref="form" @submit.prevent="save" class="ep-card" :inert="saving">
      <header>
        <h1 :id="embedded ? 'dialog-preferences-title' : 'preferences-title'">
          偏好设置
        </h1>
        <span class="live">实时预览已开启</span
        ><button
          v-if="embedded"
          type="button"
          aria-label="关闭"
          @click="emit('close')"
        >
          <Close class="ep-icon" />
        </button>
      </header>
      <p v-if="syncing" role="status">正在同步偏好设置…</p>
      <p v-if="syncError" class="ep-error" role="alert">
        {{ syncError }}
        <button
          type="button"
          :disabled="syncing"
          @click="syncPreferences().catch(() => {})"
        >
          刷新云端版本
        </button>
      </p>
      <section>
        <h2>学习模式</h2>
        <div class="mode">
          <label for="mode">常用学习模式</label>
          <AppSelect
            id="mode"
            v-model="draft.mode"
            :options="modeOptions"
            aria-label="常用学习模式"
            :teleported="!embedded"
          />
          <label for="days">考前冲刺提前天数</label>
          <div class="counter">
            <input
              id="days"
              v-model.number="draft.sprintDays"
              type="number"
              min="1"
              max="30"
              required
              :disabled="!draft.autoSprint"
            /><span>天</span
            ><button
              type="button"
              aria-label="减少一天"
              :disabled="!draft.autoSprint || draft.sprintDays <= 1"
              @click="adjust(-1)"
            >
              −</button
            ><button
              type="button"
              aria-label="增加一天"
              :disabled="!draft.autoSprint || draft.sprintDays >= 30"
              @click="adjust(1)"
            >
              +
            </button>
          </div>
        </div>
        <label class="toggle"
          ><input
            type="checkbox"
            v-model="draft.autoSprint"
          />考前自动进入冲刺模式</label
        >
      </section>
      <section>
        <h2>显示外观（点击即时预览）</h2>
        <div class="tiles">
          <button
            v-for="opt in appearanceOptions"
            :key="opt.value"
            type="button"
            class="tile"
            :aria-pressed="draft.appearance === opt.value"
            @click="draft.appearance = opt.value"
          >
            <span class="mini" :class="opt.value" aria-hidden="true"
              ><i /><b /><em
            /></span>
            <Check v-if="draft.appearance === opt.value" class="selected" />{{
              opt.label
            }}
          </button>
        </div>
        <div class="row">
          <span>主题颜色</span>
          <div class="colors">
            <button
              type="button"
              v-for="opt in themeOptions"
              :key="opt.value"
              :aria-pressed="draft.theme === opt.value"
              @click="draft.theme = opt.value"
            >
              <i :class="opt.value" />{{ opt.label }}
            </button>
          </div>
        </div>
        <div class="row">
          <label for="size">阅读字号</label>
          <div class="size">
            <output for="size" :style="{ fontSize: draft.fontSize + 'px' }"
              >示例文字 {{ draft.fontSize }}px</output
            ><span>12px</span
            ><input
              id="size"
              type="range"
              min="12"
              max="24"
              v-model.number="draft.fontSize"
            /><span>24px</span>
          </div>
        </div>
      </section>
      <section>
        <h2>排程设置</h2>
        <div class="schedule">
          <label for="minutes">单次任务偏好（分钟）</label
          ><input
            id="minutes"
            class="ep-control"
            v-model.number="draft.preferredTaskMinutes"
            type="number"
            min="15"
            max="120"
            required
            title="15–120 分钟"
          /><small title="新任务会尽量接近这个时长，已有任务的剩余时长不变。">{{
            dirty ? "保存后用于新排程" : "新任务会尽量接近此时长"
          }}</small>
          <RouterLink
            to="/availability?from=preferences"
            @click="embedded && emit('close')"
            >学习可用时间{{ weekly ? " · " + weekly : ""
            }}<strong><Right class="ep-icon" />配置时段</strong></RouterLink
          >
        </div>
        <div class="review-options">
          <label
            >自动安排休息<input
              type="checkbox"
              role="switch"
              v-model="options.breaks"
            /><small
              >累计学习 {{ draft.preferredTaskMinutes }} 分钟后休息 10
              分钟，切换课程继续累计。</small
            ></label
          >
          <label
            >学习后测验<input
              type="checkbox"
              role="switch"
              v-model="options.quiz"
            /><small
              >完成任务后，使用已授权的课程资料生成 3～5
              道题并提供错题解析。</small
            ></label
          >
          <label
            >智能间隔复习<input
              type="checkbox"
              role="switch"
              v-model="options.spaced"
            /><small
              >根据测验表现建议复习日期，确认草案后更新日历。</small
            ></label
          >
          <small
            >以上三个开关按账号保存在此浏览器。排程选项用于新生成的方案，不改变已发布计划。</small
          >
        </div>
      </section>
      <footer>
        <span role="status">{{
          dirty
            ? "有尚未保存的更改"
            : saved
              ? "设置已保存，新排程将采用已保存的偏好"
              : mockEnabled || !user
                ? "设置仅保存在本机"
                : "外观变更已实时预览，保存后同步至云端（主题色仅限本机）"
        }}</span>
        <button type="button" @click="resetDefaults">恢复默认</button
        ><button type="submit" class="primary" :disabled="syncing || saving">
          {{ saving ? "保存中…" : "保存设置" }}
        </button>
      </footer>
    </form>
  </div>
</template>
<style scoped>
.review-options {
  display: grid;
  gap: 13px;
  margin-top: 16px;
}
.review-options label {
  display: grid;
  grid-template-columns: 8em 40px 1fr;
  gap: 12px;
  align-items: center;
}
.review-options input {
  appearance: none;
  border-radius: 16px;
  width: 34px;
  height: 20px;
  border: 0;
  background: #8996aa;
  cursor: pointer;
  padding: 3px;
  margin: 0;
}
.review-options input:checked {
  background: var(--accent-fill);
}
.review-options input:before {
  content: "";
  display: block;
  width: 14px;
  height: 14px;
  background: white;
  border-radius: 100%;
}
.review-options input:checked:before {
  margin-left: auto;
}

.prefs {
  max-width: 1020px;
  margin: auto;
  container-type: inline-size;
  font-size: 14px;
}
form.ep-card {
  padding: 0 26px;
  overflow: hidden;
}
header,
footer,
.toggle,
.counter,
.colors,
.size,
.schedule,
.schedule a,
.schedule strong {
  display: flex;
  align-items: center;
  gap: 12px;
}
header {
  padding: 24px 0;
}
h1 {
  font-size: 21px;
  margin: 0;
}
h2 {
  font-size: 17px;
  margin: 0 0 18px;
}
.live,
small {
  padding: 5px 11px;
  border-radius: 18px;
  font-size: 12px;
  font-weight: 550;
}
.live {
  margin-left: auto;
  background: var(--positive-soft);
  color: var(--positive);
}
.live:before {
  content: "";
  display: inline-block;
  width: 7px;
  height: 7px;
  background: currentColor;
  border-radius: 50%;
  margin-right: 7px;
}
section {
  border-top: 1px solid var(--line);
  padding: 24px 0;
}
.mode,
.row {
  display: grid;
  align-items: center;
  gap: 16px;
  grid-template-columns: 17% 1fr 18% 1fr;
}
.mode label:nth-of-type(2) {
  padding-left: 8px;
}
.counter,
output {
  border: 1px solid var(--input-line);
  border-radius: 8px;
  min-height: 38px;
  overflow: hidden;
}
.counter {
  gap: 2px;
}
.counter span {
  margin-right: auto;
}
.counter input {
  width: 40px;
  padding: 0;
  text-align: right;
  color: inherit;
  appearance: textfield;
  background: none;
  border: none;
  font: inherit;
}
.counter input::-webkit-inner-spin-button {
  appearance: none;
}
.counter button {
  border: 0;
  border-left: 1px solid var(--input-line);
  border-radius: 0;
  width: 38px;
  font-size: 19px;
  padding: 0;
  box-shadow: none;
}
.toggle {
  margin-top: 14px;
  gap: 8px;
  cursor: pointer;
}
.toggle input {
  margin: 0;
  width: 16px;
  height: 16px;
}
input {
  accent-color: var(--accent-fill);
}
.tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}
.tiles .tile {
  position: relative;
  display: grid;
  justify-items: center;
  gap: 9px;
  padding: 16px 0 12px;
  min-width: 0;
}
.prefs button[aria-pressed="true"] {
  background: var(--soft);
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent);
}
.selected {
  position: absolute;
  right: 11px;
  top: 11px;
  width: 17px;
  height: 17px;
  padding: 2px;
  border-radius: 50%;
  background: var(--accent-fill);
  color: white;
}
.mini {
  width: 124px;
  max-width: 76%;
  aspect-ratio: 1.6;
  display: block;
  border-radius: 7px;
  background: #fcfdff;
  border: 1px solid #dce3ef;
  position: relative;
  overflow: hidden;
  --panel: #e8edf5;
}
.mini.dark {
  background: #162133;
  --panel: #2d3d53;
  border-color: #304057;
}
.mini.system {
  background: linear-gradient(90deg, #fcfdff 50%, #162133 50%);
  --panel: linear-gradient(90deg, #e8edf5 32%, #2d3d53 32%);
}
.mini:before {
  content: "";
  position: absolute;
  top: 8%;
  left: 6%;
  width: 4%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: #ef7669;
  box-shadow:
    7px 0 #eeb93e,
    14px 0 #4fc58a;
}
.mini i,
.mini b {
  position: absolute;
  left: 30%;
  right: 6%;
  height: 29%;
  border-radius: 4px;
  top: 23%;
  background: var(--panel);
}
.mini b {
  top: 61%;
}
.mini em {
  position: absolute;
  left: 6%;
  width: 18%;
  height: 5%;
  top: 25%;
  background: #95b6ed;
  box-shadow:
    0 9px #8394af55,
    0 18px #8394af55,
    0 27px #8394af55;
}
.row {
  grid-template-columns: 17% 1fr;
  margin-top: 18px;
}
.colors button {
  padding: 6px 12px;
  min-height: 35px;
}
.colors i {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  background: #285bea;
}
.colors .teal {
  background: #137c77;
}
.colors .orange {
  background: #ba5818;
}
.size {
  gap: 14px;
  color: var(--muted);
  font-size: 13px;
}
output {
  width: 36%;
  padding: 6px 12px;
  color: var(--ink);
  display: flex;
  align-items: center;
}
.size input {
  flex: 1;
  min-width: 50px;
}
.schedule {
  flex-wrap: wrap;
}
.schedule input {
  width: 94px;
}
small {
  color: var(--muted);
  background: var(--surface-alt);
}
.schedule a {
  flex: 1;
  min-width: min(100%, 315px);
  padding: 10px 14px;
  background: var(--surface-alt);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 8px;
  text-decoration: none;
  justify-content: space-between;
}
.schedule strong {
  color: var(--accent);
  gap: 4px;
  white-space: nowrap;
}
footer {
  margin: 0 -26px;
  padding: 16px 26px;
  background: var(--surface-alt);
  border-top: 1px solid var(--line);
}
footer span {
  font-size: 13px;
  color: var(--muted);
  margin-right: auto;
}
footer button {
  white-space: nowrap;
}
@container (max-width:790px) {
  .mode {
    grid-template-columns: auto 1fr;
  }
  .mode label:nth-of-type(2) {
    padding: 0;
  }
  .row {
    grid-template-columns: 100px 1fr;
  }
  .schedule a {
    flex-basis: 100%;
  }
  footer {
    flex-wrap: wrap;
  }
}
@container (max-width:560px) {
  form.ep-card {
    padding: 0 14px;
  }
  section {
    padding: 18px 0;
  }
  .row {
    grid-template-columns: 1fr;
    gap: 9px;
  }
  .tiles,
  .colors,
  .size,
  .mode {
    gap: 7px;
  }
  .colors button {
    padding: 6px;
    font-size: 12px;
  }
  .selected {
    width: 13px;
    height: 13px;
    right: 3px;
    top: 3px;
  }
  .size {
    flex-wrap: wrap;
  }
  output {
    width: 100%;
  }
  .counter button {
    width: 30px;
  }
  .schedule {
    gap: 8px;
  }
  .schedule a {
    padding: 10px 6px;
    font-size: 12px;
  }
  .schedule input {
    width: 75px;
  }
  footer {
    margin: 0 -14px;
    padding: 14px;
    justify-content: flex-end;
  }
  footer span {
    width: 100%;
  }
  .mini em {
    box-shadow:
      0 7px #8394af55,
      0 14px #8394af55;
  }
}
</style>
