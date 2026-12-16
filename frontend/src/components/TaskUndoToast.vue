<script setup lang="ts">
import { Check } from "@element-plus/icons-vue";
import { onBeforeUnmount, watch } from "vue";

const props = defineProps<{
  message: string;
  canUndo?: boolean;
  busy?: boolean;
  durationMs?: number;
}>();

const emit = defineEmits<{
  undo: [];
  dismiss: [];
}>();

let timer: ReturnType<typeof setTimeout> | undefined;

function clearTimer() {
  if (timer !== undefined) {
    clearTimeout(timer);
    timer = undefined;
  }
}

function startTimer() {
  clearTimer();
  if (!props.message) return;
  timer = setTimeout(() => {
    emit("dismiss");
  }, props.durationMs ?? 7000);
}

watch(() => props.message, startTimer, { immediate: true });
onBeforeUnmount(clearTimer);
</script>

<template>
  <Transition name="toast-fade">
    <div
      v-if="message"
      class="task-undo-toast"
      role="status"
      aria-live="polite"
      @mouseenter="clearTimer"
      @mouseleave="startTimer"
    >
      <span class="toast-icon" aria-hidden="true">
        <Check class="ep-icon" />
      </span>
      <span class="toast-msg">{{ message }}</span>
      <button
        v-if="canUndo"
        type="button"
        class="toast-undo-btn"
        :disabled="busy"
        @click="emit('undo')"
      >
        撤销
      </button>
      <button
        type="button"
        class="toast-close-btn"
        aria-label="关闭提示"
        @click="emit('dismiss')"
      >
        ×
      </button>
    </div>
  </Transition>
</template>

<style scoped>
.task-undo-toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  z-index: 60;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  max-width: min(520px, calc(100vw - 32px));
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--soft-line);
  background: color-mix(in srgb, var(--surface-elevated) 96%, transparent);
  color: var(--ink);
  box-shadow: var(--float-shadow);
  backdrop-filter: blur(8px);
}
.toast-icon {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--positive-soft);
  color: var(--positive);
  flex: none;
}
.toast-msg {
  font-size: var(--text-ui);
  font-weight: 550;
  line-height: 1.4;
}
.toast-undo-btn {
  min-height: 28px;
  padding: 2px 10px;
  border-radius: 7px;
  font-size: var(--text-caption);
  font-weight: 650;
  color: var(--accent);
  background: var(--soft);
  border: 1px solid var(--soft-line);
  flex: none;
}
.toast-undo-btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--accent) 16%, var(--surface));
}
.toast-close-btn {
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
.toast-close-btn:hover {
  color: var(--ink);
}
.toast-fade-enter-active,
.toast-fade-leave-active {
  transition:
    opacity 160ms ease,
    transform 160ms ease;
}
.toast-fade-enter-from,
.toast-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px);
}
</style>
