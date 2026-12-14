<script setup lang="ts">
import { onMounted, onUnmounted, ref, useId } from "vue";
import {
  Aim,
  ArrowRight,
  CircleCheck,
  Close,
  Lightning,
  QuestionFilled,
  Timer,
} from "@element-plus/icons-vue";
import {
  activeMode,
  autoSprintActive,
  retryPreferences,
  studyModes,
  usePreferences,
  type StudyMode,
} from "../workspace/preferences";

defineProps<{ label: string }>();
const { update, saving, syncError, pendingSync, preferences } =
  usePreferences();
const icons = { focus: Aim, fragment: Lightning, sprint: Timer };
const descriptions = {
  focus: "有整段时间，接着上次的进度阅读。",
  fragment: "只有几分钟，优先查看重点笔记。",
  sprint: "临近考试，优先复习薄弱点和必做任务。",
};
const root = ref<HTMLElement>();
const trigger = ref<HTMLButtonElement>();
const panelId = useId();
const open = ref(false);
const notice = ref("");
let timer: ReturnType<typeof setTimeout>;

function choose(mode: StudyMode) {
  open.value = false;
  if (mode === activeMode.value && !autoSprintActive.value) return;
  update({ mode });
  notice.value = "已切换至" + studyModes[mode].label;
  clearTimeout(timer);
  timer = setTimeout(() => (notice.value = ""), 2200);
}

function dismiss() {
  open.value = false;
  trigger.value?.focus();
}
function closeOutside(event: Event) {
  if (!root.value?.contains(event.target as Node)) open.value = false;
}
onMounted(() => {
  document.addEventListener("pointerdown", closeOutside);
  document.addEventListener("focusin", closeOutside);
});
onUnmounted(() => {
  clearTimeout(timer);
  document.removeEventListener("pointerdown", closeOutside);
  document.removeEventListener("focusin", closeOutside);
});
</script>

<template>
  <div ref="root" class="mode-switch" @keydown.esc="open && dismiss()">
    <div class="ep-mode" role="group" :aria-label="label">
      <button
        v-for="(mode, id) in studyModes"
        :key="id"
        type="button"
        :aria-label="mode.label"
        :aria-pressed="activeMode === id"
        :title="descriptions[id]"
        :data-tone="id"
        @click="choose(id)"
      >
        <component :is="icons[id]" class="ep-icon" aria-hidden="true" />
        <span>{{ mode.label }}</span>
      </button>
    </div>
    <button
      ref="trigger"
      type="button"
      class="mode-icon"
      aria-label="如何选择学习模式？"
      title="如何选择学习模式？"
      :aria-expanded="open"
      :aria-controls="panelId"
      @click="open = !open"
    >
      <QuestionFilled aria-hidden="true" />
    </button>
    <section
      v-show="open"
      :id="panelId"
      class="mode-guide"
      aria-label="学习模式说明"
    >
      <header>
        <h2>如何选择学习模式？</h2>
        <button
          class="mode-icon"
          type="button"
          aria-label="关闭说明"
          @click="dismiss"
        >
          <Close aria-hidden="true" />
        </button>
      </header>
      <div
        v-for="(mode, id) in studyModes"
        :key="id"
        class="mode-row"
        :data-tone="id"
      >
        <span class="mode-symbol"
          ><component :is="icons[id]" aria-hidden="true"
        /></span>
        <div>
          <strong>{{ mode.label }}</strong>
          <span v-if="activeMode === id" class="current">当前</span>
          <p>{{ descriptions[id] }}</p>
          <p v-if="id === 'sprint' && autoSprintActive" class="reason">
            距考试不超过 {{ preferences.sprintDays }} 天，已自动切换。
          </p>
        </div>
      </div>
      <footer>
        <CircleCheck
          class="ep-icon"
          aria-hidden="true"
        />切换模式不会修改复习计划
        <RouterLink to="/preferences" @click="open = false"
          >偏好设置<ArrowRight class="ep-icon" aria-hidden="true"
        /></RouterLink>
      </footer>
    </section>
    <div class="mode-status" role="status" aria-live="polite">
      <div
        v-if="!open && (notice || saving || (pendingSync && syncError))"
        class="mode-message"
      >
        <template v-if="saving">同步中…</template>
        <template v-else-if="pendingSync && syncError">
          偏好尚未同步
          <button type="button" @click="retryPreferences">重试同步</button>
        </template>
        <template v-else
          ><CircleCheck class="ep-icon" aria-hidden="true" />{{
            notice
          }}</template
        >
      </div>
    </div>
  </div>
</template>

<style scoped>
.mode-switch {
  position: relative;
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: var(--text-ui);
}
.mode-status {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.mode-message button {
  pointer-events: auto;
}
@media (min-width: 661px) {
  .mode-icon[aria-expanded="true"]::after {
    content: "";
    position: absolute;
    top: calc(100% + 6px);
    right: 10px;
    z-index: 3;
    width: 12px;
    height: 12px;
    background: var(--surface-elevated);
    border: solid var(--line);
    border-width: 1px 0 0 1px;
    transform: rotate(45deg);
  }
}
[data-tone="focus"] {
  --tone: var(--accent);
}
[data-tone="fragment"] {
  --tone: var(--positive);
}
[data-tone="sprint"] {
  --tone: var(--warning);
}
.ep-mode button[aria-pressed="true"],
.ep-mode button:hover {
  color: var(--tone);
}
.mode-switch .mode-icon {
  border: 0;
  background: transparent;
  padding: 6px;
  min-height: 32px;
  color: var(--muted);
}
.mode-icon svg {
  width: 19px;
  height: 19px;
}
.mode-switch .mode-icon:is(:hover, [aria-expanded="true"]) {
  color: var(--accent);
  background: var(--soft);
}
.mode-guide,
.mode-message {
  position: absolute;
  z-index: 2;
  top: calc(100% + 12px);
  right: 0;
  background: var(--surface-elevated);
  color: var(--ink);
  border: 1px solid var(--line);
  box-shadow: var(--float-shadow);
  border-radius: var(--radius-panel);
  animation: reveal var(--ease);
}
@keyframes reveal {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
}
.mode-guide {
  width: 368px;
  max-height: min(70dvh, 520px);
  overflow: auto;
  padding: 12px 18px 0;
  line-height: 1.55;
}
.mode-guide header,
.mode-row,
.mode-guide footer,
.mode-guide a,
.mode-message {
  display: flex;
  align-items: center;
  gap: 6px;
}
.mode-guide header {
  justify-content: space-between;
}
.mode-row {
  gap: 12px;
  padding: 13px 0;
}
.mode-row + .mode-row {
  border-top: 1px solid var(--line-soft);
}
.mode-symbol,
.current {
  color: var(--tone);
  background: color-mix(in srgb, var(--tone) 11%, transparent);
}
.mode-symbol {
  padding: 10px;
  border-radius: 10px;
  display: flex;
}
.mode-symbol svg {
  width: 22px;
  height: 22px;
}
.mode-row strong {
  font-size: var(--text-body);
}
.current {
  margin-left: 8px;
  border-radius: 4px;
  font-size: var(--text-caption);
  padding: 2px 6px;
}
.mode-row p {
  margin: 3px 0 0;
  color: var(--muted);
}
.mode-row .reason {
  color: var(--warning);
}
.mode-guide footer {
  background: var(--soft);
  padding: 13px 18px;
  margin: 0 -18px;
  color: var(--muted);
  font-size: var(--text-caption);
  flex-wrap: wrap;
}
.mode-guide a {
  margin-left: auto;
  color: var(--accent);
  font-weight: 600;
  gap: 2px;
}
.mode-message {
  padding: 10px 14px;
  white-space: nowrap;
}
.mode-message svg {
  color: var(--positive);
}
@media (max-width: 660px) {
  .mode-switch {
    position: static;
  }
  .mode-guide,
  .mode-message {
    right: 10px;
    top: calc(100% + 4px);
  }
  .mode-guide {
    width: min(368px, 100% - 20px);
    max-height: 60dvh;
  }
}
@media (max-width: 380px) {
  .ep-mode button {
    padding-inline: 5px;
  }
}
@media (max-width: 350px) {
  .ep-mode button {
    padding-inline: 3px;
    font-size: var(--text-caption);
  }
}
</style>
