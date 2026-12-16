<script setup lang="ts">
import AnswerText from "../tutor/AnswerText.vue";
import {
  useSavedTurns,
  mapSourceRefs,
  collectSourcesFromAnswer,
  type HistoryTurn,
} from "../tutor/savedTurns";
import { useSession } from "../../workspace/session";
import { onBeforeUnmount, ref } from "vue";
import type { components } from "../../types/api.generated";
import { formatUserError } from "../../workspace/jobPresentation";
import ConsentAction from "../consents/ConsentAction.vue";
import { findActiveConsent } from "../consents/data";
import { notifyJobSubmitted, getJob } from "../materials/data";
import { createCourseQuestion, getCourseQuestion } from "../tutor/api";
type Schema = components["schemas"];
const props = defineProps<{ course: Schema["Course"] }>();
defineEmits<{ note: [text: string] }>();
const { user } = useSession();
const { change, savedLabel, saveResult, warning } = useSavedTurns(
  () => user.value?.id,
  () => props.course.id,
);
const turn = ref<HistoryTurn>();
const text = defineModel<string>({ required: true });
const busy = ref(false),
  error = ref(""),
  consent = ref<InstanceType<typeof ConsentAction>>();
const answer = ref<Schema["CourseQuestion"]>();
const job = ref("");
let timer: ReturnType<typeof setTimeout> | undefined;
let live = true;
let pending: { question: string; key: string } | undefined;
onBeforeUnmount(() => {
  live = false;
  clearTimeout(timer);
});
async function poll() {
  busy.value = true;
  error.value = "";
  try {
    const current = await getJob(job.value);
    if (!live) return;
    if (current.status === "pending" || current.status === "running") {
      timer = setTimeout(poll, 1800);
      return;
    }
    if (
      current.status === "succeeded" &&
      current.result.type === "course_question"
    ) {
      const result = await getCourseQuestion(current.result.questionId);
      if (live && result.courseId === props.course.id) {
        answer.value = result;
        const parts = result.answerParts.map((p) => ({
          type: p.type,
          text: p.text,
          highlights: p.highlights ?? [],
          sources: mapSourceRefs(p.sources),
        }));
        turn.value = {
          id: "answer-" + result.id,
          mode: "qa",
          question: result.question,
          answerParts: parts,
          evidence: collectSourcesFromAnswer(parts),
          limitations: result.limitations,
        };
        saveResult(turn.value);
      }
    } else
      error.value =
        current.error?.message || "本次问答未完成，可在任务动态中查看。";
    job.value = "";
  } catch (e) {
    error.value = formatUserError(e, "加载回答失败，请重试。");
  }
  busy.value = false;
}
async function send() {
  const question = text.value.trim(),
    id = props.course.id;
  if (!question || question.length > 1000 || busy.value || job.value) return;
  busy.value = true;
  error.value = "";
  try {
    const active = await findActiveConsent("course_question", [id]);
    if (!live || id !== props.course.id || question !== text.value.trim())
      return;
    if (!active) {
      consent.value?.open();
      return;
    }
    if (!pending || pending.question !== question)
      pending = { question, key: crypto.randomUUID() };
    const result = await createCourseQuestion(id, {
      question,
      consentId: active.id,
      idempotencyKey: pending.key,
    });
    if (!live) return;
    pending = undefined;
    notifyJobSubmitted();
    job.value = result.jobId;
    answer.value = undefined;
    if (text.value.trim() === question) text.value = "";
    void poll();
  } catch (e) {
    error.value = formatUserError(e, "提交问题失败，请重试。");
  } finally {
    if (!job.value) busy.value = false;
  }
}
</script>
<template>
  <div class="ep-fields reader-qa">
    <form class="ep-fields" @submit.prevent="send">
      <label
        >向当前课程提问<textarea
          class="ep-control"
          v-model="text"
          maxlength="1000"
          rows="5"
          required
          placeholder="选中原文或直接输入问题，发送前可修改。"
        />
      </label>
      <div class="ep-actions">
        <button class="primary" :disabled="busy || !!job || !text.trim()">
          发送问题
        </button>
        <ConsentAction
          ref="consent"
          purpose="course_question"
          :courses="[course]"
          :action="text.trim() && !job ? '发送问题' : undefined"
          :request-key="text"
          @proceed="send"
          >模型授权</ConsentAction
        >
      </div>
    </form>
    <p v-if="busy" role="status">
      {{ job ? "正在生成，可离开并从任务动态查看回答。" : "正在提交…" }}
    </p>
    <p v-if="error" role="alert" class="ep-error">
      {{ error }}<button v-if="job && !busy" @click="poll">重试读取</button>
    </p>
    <p v-if="warning" role="alert">{{ warning }}</p>
    <template v-if="answer && turn"
      ><button
        class="ep-btn-sm"
        :disabled="savedLabel(turn) === '已保存'"
        @click="change(turn.id, turn)"
      >
        {{ savedLabel(turn) }}到 AI 答疑
      </button>
      <strong>{{ answer.question }}</strong>
      <section v-for="(part, i) in answer.answerParts" :key="i">
        <small>{{
          part.type === "course_evidence" ? "课程依据" : "一般性解释"
        }}</small>
        <AnswerText :part="turn.answerParts[i]"
          ><button class="ep-btn-sm" @click="$emit('note', part.text)">
            摘录到本页笔记
          </button></AnswerText
        >
        <template v-for="s in part.sources" :key="s.chunkId">
          <RouterLink
            v-if="s.valid"
            class="ep-button ep-btn-sm"
            :to="{
              path: '/learning',
              query: {
                course: course.id,
                material: s.materialId,
                page: s.page,
                chunk: s.chunkId,
              },
            }"
            >{{ s.fileName }} · P.{{ s.page }}</RouterLink
          >
          <span v-else>来源已失效</span>
        </template>
      </section>
      <small v-for="item in answer.limitations" :key="item">{{ item }}</small>
    </template>
  </div>
</template>
<style scoped>
.reader-qa {
  padding: 14px;
  overflow: auto;
  overflow-wrap: anywhere;
}
.reader-qa p {
  white-space: pre-wrap;
  line-height: 1.75;
}
textarea {
  display: block;
  width: 100%;
  resize: vertical;
  margin-top: 8px;
}
</style>
