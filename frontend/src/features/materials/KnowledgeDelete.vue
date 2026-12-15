<script setup lang="ts">
import { ref } from "vue";
import type { components } from "../../types/api.generated";
import { formatUserError } from "../../workspace/jobPresentation";
import { deleteKnowledgePoint } from "./data";

type Point = components["schemas"]["KnowledgePoint"];
const props = defineProps<{ point: Point; disabled?: boolean }>();
const emit = defineEmits<{ deleted: [point: Point] }>();
const dialog = ref<HTMLDialogElement>();
const target = ref<Point>();
const busy = ref(false);
const error = ref("");

function open() {
  target.value = props.point;
  error.value = "";
  dialog.value?.showModal();
}
async function remove() {
  const p = target.value;
  if (!p || busy.value || props.disabled || p.revision !== props.point.revision)
    return;
  busy.value = true;
  error.value = "";
  try {
    await deleteKnowledgePoint(p.id, p.revision);
    dialog.value?.close();
    emit("deleted", p);
  } catch (cause) {
    error.value = formatUserError(cause, "删除失败，请刷新后重试。");
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <button
    type="button"
    class="ep-btn-sm tone-danger"
    :disabled="disabled || busy"
    @click="open"
  >
    删除
  </button>
  <dialog
    ref="dialog"
    class="ep-dialog knowledge-delete"
    aria-label="确认删除知识点"
    @cancel="busy && $event.preventDefault()"
  >
    <form v-if="target" class="ep-fields" @submit.prevent="remove">
      <h3>删除「{{ target.title }}」？</h3>
      <p>
        将永久删除此知识点、引用关系和掌握度记录。原始资料、已有测验和已发布计划会保留。
      </p>
      <p v-if="target.revision !== point.revision" role="alert">
        内容有更新，请取消后重新核对。
      </p>
      <p v-if="error" class="ep-error" role="alert">{{ error }}</p>
      <div class="ep-actions">
        <button type="button" :disabled="busy" @click="dialog?.close()">
          取消
        </button>
        <button
          type="submit"
          class="tone-danger"
          :disabled="disabled || busy || target.revision !== point.revision"
        >
          {{ busy ? "删除中…" : "确认删除" }}
        </button>
      </div>
    </form>
  </dialog>
</template>
<style scoped>
.knowledge-delete {
  padding: 22px;
  width: min(450px, 85vw);
  max-height: 75vh;
  overflow: auto;
  overflow-wrap: anywhere;
}
.knowledge-delete p {
  margin: 0;
  line-height: 1.7;
}
</style>
