<script setup lang="ts">
import { computed, ref, useId, onMounted } from "vue";
import { useSession } from "../../workspace/session";
import type { components } from "../../types/api.generated";
import { formatUserError } from "../../workspace/jobPresentation";
import {
  listConsents,
  coversFeature,
  isAccountGrant,
  CONSENT_PURPOSE_LABELS,
  CONSENT_CATEGORY_LABELS,
  CONSENT_DATA_CATEGORIES,
  createConsent,
  LONG_TERM,
} from "./data";

type Schema = components["schemas"];
defineOptions({ inheritAttrs: false });
const props = defineProps<{
  action?: string;
  autoOpen?: boolean;
  requestKey?: string;
  purpose: Schema["ConsentPurpose"];
  courses: ReadonlyArray<Pick<Schema["Course"], "id" | "name">>;
}>();
const emit = defineEmits<{ granted: []; proceed: [] }>();
const { user } = useSession();
const title = useId();
const dialog = ref<HTMLDialogElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
const agreed = ref(false);
const busy = ref(false);
const error = ref("");

const checking = ref(false);
const existing = ref(false);
const single = ref(false);
const featureName = computed(() => CONSENT_PURPOSE_LABELS[props.purpose]);
const categories = computed(() =>
  CONSENT_DATA_CATEGORIES[props.purpose]
    .map((c) => CONSENT_CATEGORY_LABELS[c])
    .join("、"),
);
let checkSeq = 0;
const snapshot = ref("");
const actionLabel = ref("");
const signature = computed(() =>
  JSON.stringify([
    user.value?.id,
    props.purpose,
    props.courses.map((c) => [c.id, c.name]),
    props.requestKey,
    props.action,
  ]),
);

defineExpose({ open });
onMounted(() => {
  if (props.autoOpen) void open();
});
let idempotencyKey = "";

function resetAgreement() {
  agreed.value = false;
  idempotencyKey = crypto.randomUUID();
}

async function open() {
  if (busy.value || dialog.value?.open) return;
  snapshot.value = signature.value;
  actionLabel.value = props.action ?? "";

  existing.value = false;
  single.value = false;
  checking.value = true;
  const seq = ++checkSeq;
  resetAgreement();

  error.value = "";

  dialog.value?.showModal();
  try {
    const items = await listConsents();
    if (seq === checkSeq) {
      single.value = items.some(
        (item) =>
          isAccountGrant(item) ||
          (!item.courseIds.length && item.status === "revoked"),
      );
      existing.value = items.some((item) => coversFeature(item, props.purpose));
    }
  } catch (cause) {
    if (seq === checkSeq)
      error.value = formatUserError(cause, "无法读取授权状态，请关闭后重试。");
  } finally {
    if (seq === checkSeq) checking.value = false;
  }
}

function close() {
  trigger.value?.focus();
}

async function grant(proceed = false) {
  if (snapshot.value !== signature.value) {
    error.value = "请求内容已变化，请取消并重新核对。";
    return;
  }
  if (
    error.value ||
    (!agreed.value && !existing.value) ||
    busy.value ||
    checking.value
  )
    return;
  busy.value = true;
  error.value = "";
  try {
    if (!existing.value)
      await createConsent(
        single.value ? props.purpose : "ai_learning_v1",
        [],
        LONG_TERM,
        idempotencyKey,
      );
    dialog.value?.close();
    if (snapshot.value !== signature.value) return;
    if (proceed && actionLabel.value) emit("proceed");
    else emit("granted");
  } catch (cause) {
    error.value = formatUserError(cause, "创建授权失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <button
    v-if="courses.length || purpose === 'ai_learning_v1'"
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
    <form class="ep-fields" @submit.prevent="grant(!!actionLabel)">
      <h2 :id="title">
        {{
          existing
            ? "该功能已开启"
            : single
              ? "开启" + featureName
              : "开启 AI 智能学习服务"
        }}
      </h2>
      <p v-if="checking" role="status">正在核对授权…</p>
      <template v-else>
        <p v-if="single">
          仅开启「{{ featureName }}」，其他功能的授权状态保持不变。ExamPilot
          将按需向外部大模型发送{{ categories }}。
        </p>
        <p v-else>
          为提供资料解析与知识点提取、智能排程与重排、学习测验与错题解析、课程问答，ExamPilot
          需要将相关课程资料和学习数据发送至外部大模型处理。
        </p>
        <p>
          适用于本账号当前和今后新增的课程。<template v-if="!single"
            >每次仅使用该功能所需的资料、来源信息、知识点、掌握情况、考试与可用时间、任务进度或提问内容。</template
          >
        </p>
        <p>
          长期有效，可随时在个人设置的「模型授权」中单独撤销各项功能。新增用途需另行同意。
        </p>
        <label v-if="!existing" class="ep-row">
          <input v-model="agreed" type="checkbox" :disabled="busy || !!error" />
          我已阅读并同意上述数据使用说明
        </label>
        <p v-if="signature !== snapshot" role="alert">
          操作内容已变化，请关闭并重新核对。
        </p>
        <p v-if="error" class="ep-error" role="alert">{{ error }}</p>
      </template>
      <div class="ep-actions">
        <button type="button" :disabled="busy" @click="dialog?.close()">
          {{ existing || error ? "关闭" : "暂不开启" }}
        </button>
        <button
          v-if="!checking && !error && (!existing || actionLabel)"
          type="submit"
          class="primary"
          :disabled="(!existing && !agreed) || busy || signature !== snapshot"
        >
          {{
            busy
              ? "正在开启…"
              : existing
                ? "继续" + actionLabel
                : actionLabel
                  ? "同意开启并" + actionLabel
                  : "同意并开启"
          }}
        </button>
      </div>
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
