<script setup lang="ts">
import { Aim, Close, Moon, Sunny, Timer } from "@element-plus/icons-vue";
import { onMounted, ref, watch } from "vue";
import { mockEnabled } from "../../api";
import { studyModes, usePreferences } from "../../workspace/preferences";
import { useSession } from "../../workspace/session";

const props = defineProps<{ embedded?: boolean }>();
const emit = defineEmits<{ close: [] }>();
const { user } = useSession();
const {
  preferences,
  revision,
  syncing,
  saving,
  syncError,
  update,
  syncPreferences,
  savePreferencesRemote,
} = usePreferences();
const draft = ref({ ...preferences.value });
const saved = ref(false);
watch(preferences, (next) => {
  draft.value = { ...next };
});
onMounted(() => {
  if (!mockEnabled && user.value) {
    void syncPreferences().catch(() => {
      /* 错误显示在表单顶部 */
    });
  }
});
const themes = {
  blue: { label: "学习蓝", color: "#2f5c82" },
  teal: { label: "沉静青", color: "#237b73" },
  orange: { label: "暖橙", color: "#aa6428" },
} as const;
const appearances = {
  light: "浅色",
  dark: "夜间",
  system: "跟随系统",
} as const;
async function save() {
  const patch = { ...draft.value };
  const payload =
    patch.mode === preferences.value.mode &&
    patch.autoSprint === preferences.value.autoSprint &&
    patch.sprintDays === preferences.value.sprintDays
      ? {
          theme: patch.theme,
          appearance: patch.appearance,
          preferredTaskMinutes: patch.preferredTaskMinutes,
          fontSize: patch.fontSize,
        }
      : patch.mode === preferences.value.mode
        ? {
            theme: patch.theme,
            appearance: patch.appearance,
            autoSprint: patch.autoSprint,
            sprintDays: patch.sprintDays,
            preferredTaskMinutes: patch.preferredTaskMinutes,
            fontSize: patch.fontSize,
          }
        : patch;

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
        <p class="ep-muted">
          {{
            !mockEnabled && user
              ? `已关联账号云端偏好（修订 r${revision}），主题强调色保存在当前浏览器。`
              : "设置学习场景和显示方式，未登录或本地演示时保存在当前浏览器。"
          }}
        </p>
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
        <div>
          <h3>学习模式</h3>
          <small>决定首页推荐、阅读助手和诊断入口。</small>
        </div>
      </div>
      <div class="prefs-grid">
        <label
          >常用学习模式<select v-model="draft.mode">
            <option v-for="(mode, id) in studyModes" :key="id" :value="id">
              {{ mode.label }}
            </option>
          </select></label
        >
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
        />考前自动进入冲刺模式（关闭即保存为 0 天）</label
      >
      <div class="prefs-section">
        <span class="ep-metric-icon"
          ><component
            :is="draft.appearance === 'dark' ? Moon : Sunny"
            aria-hidden="true"
        /></span>
        <div>
          <h3>显示外观</h3>
          <small>独立于学习模式，可随时调整。</small>
        </div>
      </div>
      <div class="prefs-grid">
        <label
          >主题颜色<select v-model="draft.theme">
            <option v-for="(theme, id) in themes" :key="id" :value="id">
              {{ theme.label }}
            </option>
          </select></label
        >
        <label
          >界面明暗<select v-model="draft.appearance">
            <option v-for="(label, id) in appearances" :key="id" :value="id">
              {{ label }}
            </option>
          </select></label
        >
        <label
          >阅读字号（12–24 px）<input
            v-model.number="draft.fontSize"
            type="number"
            min="12"
            max="24"
            required
        /></label>
        <label
          >单次任务偏好（15–120 分钟）<input
            v-model.number="draft.preferredTaskMinutes"
            type="number"
            min="15"
            max="120"
            required
        /></label>
      </div>
      <div class="prefs-preview">
        <span :style="{ backgroundColor: themes[draft.theme].color }"></span
        >外观预览 · {{ themes[draft.theme].label }} ·
        {{ appearances[draft.appearance] }} · {{ draft.fontSize }}px · 单次
        {{ draft.preferredTaskMinutes }} 分钟
      </div>
      <div class="prefs-section">
        <span class="ep-metric-icon"><Timer aria-hidden="true" /></span>
        <div>
          <h3>排程设置</h3>
          <small>学习时段与每日上限用于生成复习计划。</small>
        </div>
      </div>
      <RouterLink
        to="/availability"
        class="ep-button prefs-link"
        @click="embedded && emit('close')"
        >配置学习可用时间</RouterLink
      >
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
  max-width: 630px;
  border: 1px solid var(--line);
  border-radius: 11px;
  background: var(--surface);
}
.prefs-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  padding: 19px 21px 14px;
  border-bottom: 1px solid var(--line-soft);
}
.prefs-header h2 {
  font-size: 18px;
}
.prefs-header button {
  padding: 4px;
  min-width: 32px;
  min-height: 32px;
  border-color: transparent;
  background: transparent;
}
.prefs-header p {
  margin: 4px 0 0;
  font-size: 12px;
}
.prefs-form {
  padding: 18px 21px 0;
}
.prefs-section {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--canvas);
}
.prefs-section small {
  color: var(--muted);
  font-size: 11px;
}
.prefs-section .ep-metric-icon {
  width: 28px;
  height: 28px;
  border-radius: 7px;
}
.prefs-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.prefs-preview {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--muted);
  border-radius: 8px;
  font-size: 12px;
}
.prefs-preview span {
  width: 13px;
  height: 13px;
  border-radius: 50%;
}
.prefs-link {
  justify-self: start;
}
.prefs-actions {
  display: flex;
  align-items: center;
  justify-content: end;
  gap: 8px;
  margin: 4px -21px 0;
  padding: 14px 21px;
  border-top: 1px solid var(--line-soft);
  background: var(--surface-alt);
}
</style>
