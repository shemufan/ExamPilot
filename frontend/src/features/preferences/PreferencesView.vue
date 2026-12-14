<script setup lang="ts">
import { Aim, Close, Moon, Sunny, Timer } from "@element-plus/icons-vue";
import { onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import AppSelect from "../../components/AppSelect.vue";
import {
  studyModes,
  usePreferences,
  type LocalPreferences,
} from "../../workspace/preferences";
import { useSession } from "../../workspace/session";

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
let baseline = { ...preferences.value };
const saved = ref(false);
function changedFields() {
  return Object.fromEntries(
    (Object.keys(draft.value) as (keyof LocalPreferences)[])
      .filter((key) => draft.value[key] !== baseline[key])
      .map((key) => [key, draft.value[key]]),
  ) as Partial<LocalPreferences>;
}
watch(preferences, (next) => {
  const edits = changedFields();
  baseline = { ...next };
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
async function save() {
  const payload = changedFields();

  if (!mockEnabled && user.value) {
    try {
      await savePreferencesRemote(payload);
      if (props.embedded) emit("close");
      else saved.value = true;
    } catch {
      /* syncError 已展示服务端错误或版本冲突提示 */
    }
    return;
  }

  update(payload);
  if (props.embedded) emit("close");
  else saved.value = true;
}
</script>
<template>
  <section
    class="prefs"
    :class="{ 'prefs-embedded': embedded }"
    :aria-labelledby="
      embedded ? 'dialog-preferences-title' : 'preferences-title'
    "
  >
    <header class="prefs-header">
      <div>
        <component
          :is="embedded ? 'h2' : 'h1'"
          :id="embedded ? 'dialog-preferences-title' : 'preferences-title'"
          >偏好设置</component
        >
      </div>
      <button
        v-if="embedded"
        type="button"
        aria-label="关闭"
        autofocus
        @click="emit('close')"
      >
        <Close class="ep-icon" aria-hidden="true" />
      </button>
    </header>
    <form
      class="prefs-form ep-fields"
      @submit.prevent="save"
      @change="saved = false"
    >
      <p v-if="syncing" class="ep-banner" role="status">
        正在同步云端偏好设置…
      </p>
      <p v-if="syncError" class="ep-error" role="alert">
        {{ syncError }}
        <button
          v-if="!mockEnabled && user"
          type="button"
          :disabled="syncing"
          @click="syncPreferences()"
        >
          刷新云端版本
        </button>
      </p>
      <div class="prefs-section">
        <span class="ep-metric-icon"><Aim aria-hidden="true" /></span>
        <h3>学习模式</h3>
      </div>
      <div class="prefs-grid">
        <label
          >常用学习模式
          <AppSelect
            v-model="draft.mode"
            :options="modeOptions"
            aria-label="常用学习模式"
            :teleported="!embedded"
          />
        </label>
        <label
          >冲刺模式提前（1–30 天）<input
            v-model.number="draft.sprintDays"
            type="number"
            min="1"
            max="30"
            :disabled="!draft.autoSprint"
            required
        /></label>
      </div>
      <label
        ><input
          v-model="draft.autoSprint"
          type="checkbox"
        />考前自动进入冲刺模式</label
      >
      <div class="prefs-section">
        <span class="ep-metric-icon"
          ><component
            :is="draft.appearance === 'dark' ? Moon : Sunny"
            aria-hidden="true"
        /></span>
        <h3>显示外观</h3>
      </div>
      <div class="prefs-grid">
        <label
          >主题颜色（当前浏览器）
          <AppSelect
            v-model="draft.theme"
            :options="themeOptions"
            aria-label="主题颜色（当前浏览器）"
            :teleported="!embedded"
          />
        </label>
        <label
          >界面明暗
          <AppSelect
            v-model="draft.appearance"
            :options="appearanceOptions"
            aria-label="界面明暗"
            :teleported="!embedded"
          />
        </label>
        <label
          >阅读字号（12–24 px）<input
            v-model.number="draft.fontSize"
            type="number"
            min="12"
            max="24"
            required
        /></label>
      </div>
      <div class="prefs-section">
        <span class="ep-metric-icon"><Timer aria-hidden="true" /></span>
        <h3>排程设置</h3>
      </div>
      <div class="prefs-grid">
        <label
          >单次任务偏好（15–120 分钟）<input
            v-model.number="draft.preferredTaskMinutes"
            type="number"
            min="15"
            max="120"
            required
          />
          <small class="ep-muted"
            >生成计划时，新任务会尽量接近这个时长。已有任务的剩余时长不变。</small
          >
        </label>
        <RouterLink
          to="/availability?from=preferences"
          class="ep-button tone-teal prefs-link"
          @click="embedded && emit('close')"
          >配置学习可用时间</RouterLink
        >
      </div>
      <div class="prefs-actions">
        <span v-if="saved" role="status">已保存</span>
        <button v-if="embedded" type="button" @click="emit('close')">
          取消
        </button>
        <button class="primary" type="submit" :disabled="saving || syncing">
          {{ saving ? "正在保存…" : "保存设置" }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.prefs:not(.prefs-embedded) {
  max-width: 760px;
  overflow: clip;
  box-shadow: var(--shadow);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface);
}
.prefs-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 19px 21px 14px;
  border-bottom: 1px solid var(--line-soft);
}
.prefs-header h2 {
  font-size: 18px;
}
.prefs-header button {
  padding: var(--space-1);
  min-width: 32px;
  min-height: 32px;
  border-color: transparent;
  background: transparent;
}
.prefs-header p {
  margin: 4px 0 0;
  font-size: var(--text-caption);
}
.prefs-form {
  padding: 18px 21px 0;
}
.prefs-section {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 4px 0 12px;
  border-bottom: 1px solid var(--line-soft);
  font-size: var(--text-heading);
}
.prefs-section small {
  color: var(--muted);
  font-size: var(--text-caption);
}
.prefs-section .ep-metric-icon {
  width: 22px;
  height: 22px;
  background: transparent;
  border: none;
  color: var(--accent);
}
.prefs-grid {
  align-items: start;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-4);
}
.prefs-link {
  justify-self: start;
  align-self: center;
}
.prefs-actions {
  display: flex;
  align-items: center;
  justify-content: end;
  gap: var(--space-2);
  margin: 4px -21px 0;
  flex-wrap: wrap;
  padding: 14px 21px;
  border-top: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
</style>
