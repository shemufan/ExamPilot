<script setup lang="ts">
import { ref, watch } from "vue";
import {
  normalizedRegion,
  regionStyle,
  regionText,
  type Region,
} from "./regions";
const props = defineProps<{
  surface: HTMLElement;
  page: number;
  mode: "notes" | "";
  marks: { id: string; region: Region; first: boolean }[];
  active: string;
}>();
const emit = defineEmits<{ pick: [region: Region, text: string] }>();
const preview = ref<Region>();
let origin: { x: number; y: number; pointer: number } | undefined;
function position(e: PointerEvent) {
  const rect = props.surface.getBoundingClientRect();
  return {
    x: (e.clientX - rect.left) / rect.width,
    y: (e.clientY - rect.top) / rect.height,
  };
}
function begin(e: PointerEvent) {
  if (!props.mode || !e.isPrimary || e.button !== 0) return;
  e.preventDefault();
  const target = e.currentTarget as HTMLElement;
  target.setPointerCapture(e.pointerId);
  origin = { ...position(e), pointer: e.pointerId };
}
function move(e: PointerEvent) {
  if (origin && origin.pointer === e.pointerId)
    preview.value = normalizedRegion(props.page, origin, position(e));
}
function clear() {
  origin = undefined;
  preview.value = undefined;
}
watch(() => [props.page, props.surface, props.mode], clear);
function end(e: PointerEvent) {
  if (!origin || origin.pointer !== e.pointerId) return;
  move(e);
  const region = preview.value,
    rect = props.surface.getBoundingClientRect();
  clear();
  if (
    region &&
    region.width * rect.width >= 4 &&
    region.height * rect.height >= 4
  )
    emit("pick", region, regionText(props.surface, region));
}
</script>
<template>
  <Teleport :to="surface">
    <i
      v-for="(mark, i) in marks"
      :key="i"
      :data-note="mark.id"
      :data-first="mark.first"
      :style="regionStyle(mark.region)"
      class="pdf-region"
      :class="{
        chosen: mark.id === active,

        draft: mark.id === 'draft',
      }"
      aria-hidden="true"
    ></i>
    <div
      v-if="mode"
      class="pdf-region-layer"
      :data-mode="mode"
      @pointerdown="begin"
      @pointermove="move"
      @pointerup="end"
      @lostpointercapture="clear"
      @pointercancel="clear"
    >
      <i
        class="pdf-region draft"
        v-if="preview"
        :style="regionStyle(preview)"
      ></i>
    </div>
  </Teleport>
</template>
<style scoped>
.pdf-region-layer {
  position: absolute;
  inset: 0;
  z-index: 3;
  touch-action: none;
  user-select: none;
  cursor: crosshair;
}
.pdf-region {
  display: block;
  position: absolute;
  pointer-events: none;
  z-index: 2;
  background: rgb(255 220 38 / 45%);
  mix-blend-mode: multiply;
  border-radius: 2px;
}
.pdf-region.chosen {
  outline: 2px solid #da9f0c;
}
.pdf-region.draft {
  outline: 1px dashed #b57a00;
}
</style>
