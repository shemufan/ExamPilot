<script setup lang="ts">
import { ref, watch } from "vue";
import KnowledgeText from "../materials/KnowledgeText.vue";
import TextHighlight from "../../components/TextHighlight.vue";
import { createMaterialNote } from "../materials/data";
import type { AnswerSection } from "./savedTurns";
const props = defineProps<{ part: AnswerSection }>();
const status = ref(""),
  sending = ref(false),
  done = ref(false);
let key = crypto.randomUUID();
watch(
  () => props.part,
  () => {
    status.value = "";
    done.value = false;
    key = crypto.randomUUID();
  },
);
async function save() {
  const ref = props.part.sources.find((s) => s.valid);
  if (!ref || sending.value || done.value) return;
  sending.value = true;
  try {
    await createMaterialNote(ref.materialId, {
      quote: "",
      page: ref.page,
      text: props.part.text,
      idempotencyKey: key,
    });
    done.value = true;
    status.value = "已存至 " + ref.fileName + " 第 " + ref.page + " 页";
  } catch (e) {
    status.value = e instanceof Error ? e.message : "保存失败，请重试";
  } finally {
    sending.value = false;
  }
}
</script>
<template>
  <KnowledgeText v-if="/[*$\\#]|\n|\x60/.test(part.text)" :text="part.text" />
  <p v-else><TextHighlight :text="part.text" :phrases="part.highlights" /></p>
  <slot
    ><button
      v-if="part.sources.some((s) => s.valid) && part.text.length <= 2000"
      class="ep-btn-sm"
      :disabled="sending || done"
      @click="save"
    >
      存为首个有效来源页的笔记</button
    ><small role="status">{{ status }}</small></slot
  >
</template>
