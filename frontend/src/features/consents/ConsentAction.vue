<script setup lang="ts">
import { computed, ref, useId } from "vue";
import AppSelect from "../../components/AppSelect.vue";
import type { components } from "../../types/api.generated";
import { formatUserError } from "../../workspace/jobPresentation";
import {
  CONSENT_CATEGORY_LABELS,
  CONSENT_DATA_CATEGORIES,
  CONSENT_PURPOSE_LABELS,
  createConsent,
} from "./data";

const expiresOptions = [
  { value: 3600, label: "1 小时" },
  { value: 21600, label: "6 小时" },
  { value: 86400, label: "24 小时" },
] as const;

type Schema = components["schemas"];
defineOptions({ inheritAttrs: false });
const props = defineProps<{
  purpose: Schema["ConsentPurpose"];
  courses: ReadonlyArray<Pick<Schema["Course"], "id" | "name">>;
}>();
const emit = defineEmits<{ granted: [] }>();
const title = useId();
const dialog = ref<HTMLDialogElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
const agreed = ref(false);
const busy = ref(false);
const error = ref("");
const granted = ref(false);
const requested = ref(props.courses);
const expires = ref(86400);
const scopeName = computed(() =>
  requested.value.map((course) => course.name).join("、"),
);
let idempotencyKey = "";

function resetAgreement() {
  agreed.value = false;
  idempotencyKey = crypto.randomUUID();
}

function open() {
  requested.value = [...props.courses];
  resetAgreement();
  granted.value = false;
  error.value = "";
  expires.value = 86400;
  dialog.value?.showModal();
}

function close() {
  trigger.value?.focus();
  if (granted.value) emit("granted");
}

async function grant() {
  if (!agreed.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await createConsent(
      props.purpose,
      requested.value.map((course) => course.id),
      expires.value,
      idempotencyKey,
    );
    granted.value = true;
  } catch (cause) {
    error.value = formatUserError(cause, "创建授权失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <button
    v-if="courses.length"
    ref="trigger"
    type="button"
    aria-haspopup="dialog"
    v-bind="$attrs"
    @click="open"
  >
    <slot>模型授权</slot>
  </button>
  <RouterLink v-else v-bind="$attrs" class="ep-button" to="/consents"
    ><slot>模型授权</slot></RouterLink
  >

  <dialog
    ref="dialog"
    class="ep-dialog consent-action"
    :aria-labelledby="title"
    @close="close"
    @cancel="busy && $event.preventDefault()"
  >
    <form class="ep-fields" @submit.prevent="grant">
      <h2 :id="title">确认模型授权</h2>
      <p>
        <strong>{{ CONSENT_PURPOSE_LABELS[purpose] }}</strong>
      </p>
      <p>课程范围：{{ scopeName }}</p>
      <p>
        数据类别：{{
          CONSENT_DATA_CATEGORIES[purpose]
            .map((item) => CONSENT_CATEGORY_LABELS[item])
            .join("、")
        }}
      </p>
      <template v-if="!granted">
        <label
          >有效期
          <AppSelect
            v-model="expires"
            :options="expiresOptions"
            :disabled="busy"
            :teleported="false"
            aria-label="授权有效期"
            @change="resetAgreement"
          />
        </label>
        <label class="ep-row">
          <input v-model="agreed" type="checkbox" :disabled="busy" />
          我确认允许外部模型在所选有效期内为此用途处理上述数据。
        </label>
        <p v-if="error" class="ep-error" role="alert">{{ error }}</p>
        <div class="ep-actions">
          <button type="submit" class="primary" :disabled="!agreed || busy">
            确认授权
          </button>
          <button type="button" :disabled="busy" @click="dialog?.close()">
            取消
          </button>
        </div>
      </template>
      <template v-else>
        <p role="status">授权已生效。返回后可继续刚才的操作。</p>
        <button type="button" class="primary" @click="dialog?.close()">
          返回当前操作
        </button>
      </template>
    </form>
  </dialog>
</template>

<style scoped>
.consent-action {
  padding: var(--space-6);
  max-height: calc(100dvh - 32px);
  overflow: auto;
}
.consent-action p {
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
