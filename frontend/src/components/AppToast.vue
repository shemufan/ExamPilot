<script setup lang="ts">
import {
  Check,
  CircleClose,
  InfoFilled,
  Warning,
} from "@element-plus/icons-vue";
import { onBeforeUnmount, watch } from "vue";
import { useToast, type ToastTone } from "../workspace/toast";

const { currentToast, dismissToast } = useToast();

const toneIcons: Record<ToastTone, typeof Check> = {
  success: Check,
  info: InfoFilled,
  warning: Warning,
  error: CircleClose,
};

let timer: ReturnType<typeof setTimeout> | undefined;

function clearTimer() {
  if (timer !== undefined) {
    clearTimeout(timer);
    timer = undefined;
  }
}

function startTimer() {
  clearTimer();
  const item = currentToast.value;
  if (!item) return;
  const { id, durationMs } = item;
  timer = setTimeout(() => {
    dismissToast(id);
  }, durationMs);
}

watch(
  () => currentToast.value?.id,
  () => {
    startTimer();
  },
  { immediate: true },
);

onBeforeUnmount(clearTimer);
</script>

<template>
  <Transition name="app-toast-fade">
    <div
      v-if="currentToast"
      :key="currentToast.id"
      class="app-toast"
      :data-tone="currentToast.tone"
      :role="currentToast.tone === 'error' ? 'alert' : 'status'"
      :aria-live="currentToast.tone === 'error' ? 'assertive' : 'polite'"
      @mouseenter="clearTimer"
      @mouseleave="startTimer"
    >
      <span class="app-toast-icon" aria-hidden="true">
        <component :is="toneIcons[currentToast.tone]" class="ep-icon" />
      </span>
      <span class="app-toast-msg">{{ currentToast.message }}</span>
      <button
        type="button"
        class="app-toast-close"
        aria-label="关闭提示"
        @click="dismissToast(currentToast.id)"
      >
        ×
      </button>
    </div>
  </Transition>
</template>

<style scoped>
.app-toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  z-index: 65;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  max-width: min(480px, calc(100vw - 32px));
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--soft-line);
  background: color-mix(in srgb, var(--surface-elevated) 96%, transparent);
  color: var(--ink);
  box-shadow: var(--float-shadow);
  backdrop-filter: blur(8px);
}
.app-toast[data-tone="warning"] {
  border-color: var(--amber-line);
}
.app-toast[data-tone="error"] {
  border-color: var(--danger-line);
}
.app-toast-icon {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--positive-soft);
  color: var(--positive);
  flex: none;
}
.app-toast[data-tone="info"] .app-toast-icon {
  background: var(--soft);
  color: var(--accent);
}
.app-toast[data-tone="warning"] .app-toast-icon {
  background: var(--warning-soft);
  color: var(--warning);
}
.app-toast[data-tone="error"] .app-toast-icon {
  background: var(--danger-soft);
  color: var(--danger);
}
.app-toast-msg {
  font-size: var(--text-ui);
  font-weight: 550;
  line-height: 1.4;
}
.app-toast-close {
  min-height: 24px;
  width: 24px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 16px;
  line-height: 1;
  flex: none;
}
.app-toast-close:hover {
  color: var(--ink);
  background: transparent;
}
.app-toast-fade-enter-active,
.app-toast-fade-leave-active {
  transition:
    opacity 160ms ease,
    transform 160ms ease;
}
.app-toast-fade-enter-from,
.app-toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px);
}
</style>
