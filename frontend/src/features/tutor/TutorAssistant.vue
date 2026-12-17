<script setup lang="ts">
import { ChatDotRound, Minus, Rank } from "@element-plus/icons-vue";
import {
  defineAsyncComponent,
  nextTick,
  onMounted,
  onUnmounted,
  ref,
  watch,
} from "vue";
import { useRoute } from "vue-router";

const TutorView = defineAsyncComponent(() => import("./TutorView.vue"));
const route = useRoute();
const open = ref(false);
const mounted = ref(false);
const dock = ref<HTMLElement>();
const launcher = ref<HTMLButtonElement>();
const minimize = ref<HTMLButtonElement>();
const right = ref(24);
const bottom = ref(24);

function place(x: number, y: number) {
  if (!dock.value) return;
  const { offsetWidth, offsetHeight } = dock.value;
  right.value = Math.max(10, Math.min(x, window.innerWidth - offsetWidth - 10));
  bottom.value = Math.max(
    10,
    Math.min(y, window.innerHeight - offsetHeight - 10),
  );
}
function fit() {
  place(right.value, bottom.value);
}

async function show() {
  mounted.value = true;
  open.value = true;
  await nextTick();
  fit();
  minimize.value?.focus({ preventScroll: true });
}

async function hide() {
  open.value = false;
  await nextTick();
  launcher.value?.focus({ preventScroll: true });
}

let drag:
  | { id: number; x: number; y: number; right: number; bottom: number }
  | undefined;
let moved = false;

function start(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return;
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
  moved = false;
  drag = {
    id: event.pointerId,
    x: event.clientX,
    y: event.clientY,
    right: right.value,
    bottom: bottom.value,
  };
}
function move(event: PointerEvent) {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (!moved && Math.hypot(dx, dy) < 5) return;
  moved = true;
  place(drag.right - dx, drag.bottom - dy);
}
function launch(event: MouseEvent) {
  if (!moved || event.detail === 0) void show();
  moved = false;
}
function handleEscape(event: KeyboardEvent) {
  if (open.value && !(event.target as Element).closest("dialog[open]")) {
    void hide();
  }
}
function followLink(event: MouseEvent) {
  if ((event.target as Element).closest("a[href]")) open.value = false;
}
watch(
  () => route.fullPath,
  () => {
    if (route.path === "/tutor") void show();
  },
  { immediate: true },
);
onMounted(() => {
  fit();
  window.addEventListener("resize", fit);
});
onUnmounted(() => window.removeEventListener("resize", fit));
</script>

<template>
  <div
    ref="dock"
    class="assistant-dock"
    :style="{ right: right + 'px', bottom: bottom + 'px' }"
    @pointermove="move"
    @lostpointercapture="drag = undefined"
    @keydown.esc="handleEscape"
  >
    <button
      v-show="!open"
      ref="launcher"
      type="button"
      class="assistant-launcher assistant-glow"
      aria-label="打开 AI 答疑助手"
      title="AI 答疑 · 拖动可移动"
      :aria-expanded="open"
      @pointerdown="start"
      @click="launch"
    >
      <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path
          d="M10 3C11.3 9.6 12.4 10.7 19 12C12.4 13.3 11.3 14.4 10 21C8.7 14.4 7.6 13.3 1 12C7.6 10.7 8.7 9.6 10 3Z"
        />
        <path
          fill="#abeaff"
          d="M19 0.5Q19.5 4 23 4.5Q19.5 5 19 8.5Q18.5 5 15 4.5Q18.5 4 19 0.5Z"
        />
        <circle cx="19.5" cy="19" r="1.6" fill="#ffcef2" />
      </svg>
      <span>AI 答疑</span>
    </button>
    <section
      v-if="mounted"
      v-show="open"
      role="dialog"
      aria-label="AI 答疑助手"
      class="assistant-window assistant-glow"
      @click="followLink"
    >
      <header class="assistant-bar">
        <div class="assistant-grip" title="拖动调整位置" @pointerdown="start">
          <ChatDotRound aria-hidden="true" />
          <strong>AI 答疑</strong>
          <Rank aria-hidden="true" />
        </div>
        <button
          type="button"
          ref="minimize"
          class="assistant-hide"
          title="收起"
          aria-label="收起 AI 答疑助手"
          @click="hide"
        >
          <Minus aria-hidden="true" />
        </button>
      </header>
      <TutorView />
    </section>
  </div>
</template>

<style scoped>
.assistant-dock {
  position: fixed;
  z-index: 90;
  width: max-content;
  max-width: calc(100vw - 20px);
  line-height: 1.5;
  --aura: linear-gradient(
    115deg,
    #559aff 0%,
    #68deef 15%,
    #9084ff 32%,
    #e995de 46%,
    #9876ff 60%,
    #52c9fc 76%,
    #648aff 90%,
    #b793ff 100%
  );
}
.assistant-dock :deep(.assistant-glow) {
  position: relative;
  --rim-width: 2px;
}
.assistant-dock :deep(.assistant-glow)::before {
  content: "";
  position: absolute;
  pointer-events: none;
  inset: 0;
  border-radius: inherit;
  padding: var(--rim-width);
  background: var(--aura) 50% 50% / 240% 100%;
  mask:
    linear-gradient(white 0 0) content-box,
    linear-gradient(white 0 0);
  mask-composite: exclude;
  z-index: 1;
}
@media (prefers-reduced-motion: no-preference) {
  .assistant-dock :deep(.assistant-glow)::before {
    animation: assistant-sweep 6s ease-in-out infinite alternate;
  }
  @keyframes assistant-sweep {
    from {
      background-position: 0% 50%;
    }
    to {
      background-position: 100% 50%;
    }
  }
}
@media (forced-colors: active) {
  .assistant-dock :deep(.assistant-glow) {
    outline: 2px solid Highlight;
  }
  .assistant-dock :deep(.assistant-glow)::before {
    display: none;
  }
}
.assistant-dock .assistant-launcher {
  padding: 0 17px;
  min-height: 48px;
  gap: 8px;
  border-radius: 24px;
  color: white;
  background: linear-gradient(115deg, #244ab1, #563aba);
  border: 0;
  box-shadow:
    -3px 2px 15px rgb(61 160 255 / 28%),
    4px 3px 18px rgb(160 94 245 / 24%);
  touch-action: none;
  user-select: none;
  cursor: grab;
}
.assistant-dock .assistant-launcher:hover {
  background: linear-gradient(115deg, #2854be, #6843d3);
  box-shadow:
    -3px 2px 19px rgb(61 160 255 / 40%),
    4px 3px 22px rgb(160 94 245 / 34%);
}
.assistant-launcher svg,
.assistant-bar svg {
  width: 22px;
  height: 22px;
}
.assistant-dock .assistant-window {
  --rim-width: 1px;
  width: min(408px, calc(100vw - 20px));
  height: min(620px, calc(100dvh - 20px));
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border: 0;
  background: var(--surface);
  box-shadow:
    -3px 0 19px rgb(70 156 248 / 14%),
    4px 2px 20px rgb(171 107 242 / 14%),
    0 12px 50px rgb(19 44 84 / 20%),
    0 2px 8px rgb(19 44 84 / 8%);
  border-radius: 20px;
}
.assistant-bar {
  display: flex;
  align-items: center;
  padding: 0 10px 0 16px;
  color: white;
  background: linear-gradient(
    115deg,
    var(--accent-fill),
    color-mix(in srgb, var(--accent-fill) 78%, #5063d2)
  );
}
.assistant-grip {
  display: flex;
  align-items: center;
  flex: 1;
  gap: 9px;
  height: 52px;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.assistant-grip svg:last-child {
  width: 16px;
  margin-left: auto;
  margin-right: 14px;
  opacity: 0.65;
}
.assistant-grip:active,
.assistant-dock .assistant-launcher:active {
  cursor: grabbing;
}
.assistant-bar .assistant-hide {
  min-height: 34px;
  width: 34px;
  padding: 0;
  color: white;
  background: transparent;
  border: 0;
}
.assistant-bar .assistant-hide:hover {
  background: rgb(255 255 255 / 18%);
  color: white;
}
@media (max-width: 600px) {
  .assistant-dock .assistant-launcher {
    width: 48px;
    padding: 0;
  }
  .assistant-launcher span {
    display: none;
  }
}
</style>
