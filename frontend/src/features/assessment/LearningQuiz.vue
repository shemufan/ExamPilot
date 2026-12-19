<script setup lang="ts">
import ConsentAction from "../consents/ConsentAction.vue";
import { ApiError } from "../../api/errors";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import type { components } from "../../types/api.generated";
import { recordStudyActivity } from "../../workspace/readingPosition";
import { useCourses } from "../../workspace/courses";
import { useSession } from "../../workspace/session";
import { formatUserError } from "../../workspace/jobPresentation";
import {
  AssessmentConsentRequired,
  generateAssessment,
  getAssessment,
  submitAssessment,
} from "./api";
import { getJob, listKnowledge, notifyJobSubmitted } from "../materials/data";
import KnowledgeText from "../materials/KnowledgeText.vue";
import {
  reviewBeforeExam,
  reviewOptions,
  completedQuiz,
  rememberPaper,
  reviewRevision,
  dateLabel,
  intervalDays,
  resultLink,
} from "./memory";
type S = components["schemas"];
const emit = defineEmits<{ viewPlan: [] }>();
const dialog = ref<HTMLDialogElement>();
const task = ref<S["StudyTask"]>(),
  paper = ref<S["Assessment"]>(),
  result = ref<S["AssessmentResult"]>();
const titles = ref<Record<string, string>>({});
const answers = ref<Record<string, S["OptionId"]>>({});
const index = ref(0),
  error = ref(""),
  busy = ref(false),
  analysis = ref(false),
  elapsed = ref(0);
const question = computed(() => paper.value?.questions[index.value]);
const wrong = computed(
  () =>
    result.value?.questionResults.filter((r) => r.isCorrect === false) ?? [],
);
const mistake = computed(() => wrong.value[index.value]);
const original = computed(() =>
  paper.value?.questions.find((q) => q.id === mistake.value?.questionId),
);
const groups = computed(() => {
  const groups = new Map<
    string,
    { id: string; correct: number; total: number }
  >();
  for (const r of result.value?.questionResults ?? []) {
    if (r.isCorrect === null || r.validity !== "valid") continue;
    const id = r.knowledgePointId;
    const row = groups.get(id) ?? { id, correct: 0, total: 0 };
    row.total++;
    if (r.isCorrect) row.correct++;
    groups.set(id, row);
  }
  return [...groups.values()].sort(
    (a, b) => a.correct / a.total - b.correct / b.total,
  );
});
const { courses } = useCourses();
const consentAction = ref<InstanceType<typeof ConsentAction>>();
const authorization = ref<"needed" | "granted">();
const retryKnowledgePoint = ref<string>();
const consentCourses = computed(() =>
  courses.value.filter((c) => c.id === task.value?.courseId),
);
function resumeQuiz() {
  if (task.value && !busy.value)
    void open(task.value, retryKnowledgePoint.value);
}
const due = computed(() => {
  const first = groups.value[0];
  if (!first || !result.value || !reviewOptions.value.spaced) return "";
  const target = reviewBeforeExam(
    Date.parse(result.value.submittedAt) +
      intervalDays((first.correct / first.total) * 100, first.total) * 86400000,
    courses.value.find((c) => c.id === task.value?.courseId)?.examAt,
  );
  return target === null ? "" : dateLabel(target);
});
let generation = 0,
  started = 0,
  submitKey = "";
function viewPlan() {
  close();
  emit("viewPlan");
}
function close() {
  generation++;
  authorization.value = undefined;
  dialog.value?.close();
  task.value = undefined;
  paper.value = undefined;
  result.value = undefined;
}
onBeforeUnmount(close);
watch(() => useSession().user.value?.id, close);
async function open(row: S["StudyTask"], retryPoint?: string) {
  if (
    !retryPoint &&
    row.status === "completed" &&
    (completedQuiz(row.taskKey) ||
      !reviewOptions.value.quiz ||
      row.kind === "optional_diagnostic" ||
      !row.sourceRefs.some((s) => s.valid))
  )
    return;
  const token = ++generation;
  task.value = row;
  authorization.value = undefined;
  retryKnowledgePoint.value = retryPoint;
  analysis.value = false;
  result.value = undefined;
  paper.value = undefined;
  index.value = 0;
  error.value = "";
  answers.value = {};
  busy.value = true;
  submitKey = "";
  if (!dialog.value?.open) dialog.value?.showModal();
  try {
    const points = await listKnowledge(row.courseId);
    if (token !== generation) return;
    const eligible = points.filter(
      (p) =>
        p.included &&
        p.eligibleForAssessment &&
        row.knowledgePointIds.includes(p.id) &&
        (!retryPoint || p.id === retryPoint),
    );
    if (!eligible.length) throw new Error("这项任务暂无可用于出题的资料。");
    titles.value = Object.fromEntries(eligible.map((p) => [p.id, p.title]));
    const ids = eligible.slice(0, 5).map((p) => p.id);
    const receipt = await generateAssessment(
      row.courseId,
      "retest",
      retryPoint ? 1 : Math.min(5, Math.max(3, ids.length + 1)),
      crypto.randomUUID(),
      ids,
    );
    if (token !== generation) return;
    notifyJobSubmitted();
    for (let i = 0; i < 120; i++) {
      if (token !== generation) return;
      const job = await getJob(receipt.jobId);
      if (token !== generation) return;
      if (job.status === "failed" || job.status === "cancelled") {
        if (
          job.error.code === "MODEL_CONSENT_REQUIRED" ||
          job.error.code === "MODEL_CONSENT_REVOKED"
        )
          throw new AssessmentConsentRequired();
        throw new Error(job.error.message);
      }
      if (job.status === "succeeded" && job.result?.type === "assessment") {
        const data = await getAssessment(job.result.assessmentId);
        if (token !== generation) return;
        if (!data.questions.length) throw new Error("未生成有效题目。");
        rememberPaper(data.id, [], undefined, row.taskKey);
        paper.value = data;
        started = Date.now();
        return;
      }
      await new Promise((r) => setTimeout(r, 1800));
    }
    throw new Error("出题仍在进行，请稍后到诊断测评查看。");
  } catch (e) {
    if (token !== generation) return;
    if (
      e instanceof AssessmentConsentRequired ||
      (e instanceof ApiError &&
        (e.code === "MODEL_CONSENT_REQUIRED" ||
          e.code === "MODEL_CONSENT_REVOKED"))
    ) {
      authorization.value = "needed";
      await nextTick();
      if (token === generation && dialog.value?.open)
        consentAction.value?.open();
    } else error.value = formatUserError(e, "无法出题，请检查资料与测评授权。");
  } finally {
    if (token === generation) busy.value = false;
  }
}
async function submit() {
  const data = paper.value;
  if (!data || busy.value) return;
  const token = generation;
  busy.value = true;
  error.value = "";
  try {
    submitKey ||= crypto.randomUUID();
    const res = await submitAssessment(
      data.id,
      data.questions.map((q) => ({
        questionId: q.id,
        optionId: answers.value[q.id],
      })),
      submitKey,
    );
    if (token !== generation) return;
    result.value = res;
    elapsed.value = Math.round((Date.now() - started) / 1000);
    index.value = 0;
    rememberPaper(
      data.id,
      groups.value.map((g) => g.id),
      res.submittedAt,
      task.value?.taskKey,
    );
    recordStudyActivity({
      type: "assessment_done",
      courseId: data.courseId,
      assessmentId: data.id,
      wrongCount: wrong.value.length,
      score: res.score,
      at: Date.now(),
    });
    reviewRevision.value++;
  } catch (e) {
    if (token === generation)
      error.value = formatUserError(e, "提交失败，请重试。");
  } finally {
    if (token === generation) busy.value = false;
  }
}
defineExpose({ open, close });
</script>
<template>
  <dialog
    ref="dialog"
    class="ep-card quiz"
    aria-labelledby="learning-quiz-title"
    @cancel.prevent="close"
  >
    <header class="ep-card-head">
      <h2 id="learning-quiz-title">
        {{ analysis ? "错题解析" : result ? "测验结果" : "学习后测验" }}
      </h2>
      <button aria-label="关闭" @click="close">×</button>
    </header>
    <p v-if="error" role="alert" class="ep-error">{{ error }}</p>
    <template v-if="task && paper && result">
      <template v-if="analysis && mistake">
        <div class="ep-card-head">
          <b>{{ titles[mistake.knowledgePointId] }}</b
          >错题 {{ index + 1 }} / {{ wrong.length }}
        </div>
        <KnowledgeText v-if="original" :text="original.stem" />
        <div
          v-for="opt in original?.options"
          :key="opt.id"
          class="choice"
          :class="{
            right: opt.id === mistake.correctOptionId,
            bad: opt.id === mistake.selectedOptionId,
          }"
        >
          <b>{{ opt.id }}</b
          ><KnowledgeText :text="opt.text" /><small>{{
            opt.id === mistake.correctOptionId
              ? "正确答案"
              : opt.id === mistake.selectedOptionId
                ? "你的答案"
                : ""
          }}</small>
        </div>
        <h3>答案解析</h3>
        <KnowledgeText :text="mistake.explanation" />
        <div v-for="s in mistake.sources" :key="s.chunkId">
          <RouterLink
            v-if="s.valid"
            @click="close"
            :to="{
              path: '/learning',
              query: {
                course: task.courseId,
                material: s.materialId,
                page: s.page,
                chunk: s.chunkId,
              },
            }"
            >{{ s.fileName }} · 第 {{ s.page }} 页 定位原文 ↗</RouterLink
          ><small v-else>来源已失效</small>
        </div>
        <footer>
          <button
            @click="
              analysis = false;
              index = 0;
            "
          >
            返回结果</button
          ><button v-if="index" @click="index--">上一题</button
          ><button v-if="index + 1 < wrong.length" @click="index++">
            下一题</button
          ><button
            class="primary"
            @click="open(task, mistake.knowledgePointId)"
          >
            再练一道
          </button>
        </footer>
      </template>
      <template v-else>
        <div class="score">
          <strong :style="{ '--percent': (result.score ?? 0) + '%' }"
            ><span>{{
              result.score === null ? "—" : result.score + "%"
            }}</span></strong
          >
          <div>
            <h3>{{ task.title }}</h3>
            答对 {{ result.correctCount }} /
            {{ result.validQuestionCount }} 道有效题 · 用时
            {{ Math.floor(elapsed / 60) }} 分 {{ elapsed % 60 }} 秒
          </div>
        </div>
        <h3>知识点表现</h3>
        <div v-for="g in groups" :key="g.id" class="point">
          <span>{{ titles[g.id] }}</span
          ><progress :value="g.correct" :max="g.total" />{{ g.correct }} /
          {{ g.total }}
          <span class="ep-badge">{{
            g.correct === g.total ? "全部答对" : "需巩固"
          }}</span>
        </div>
        <p v-if="due" class="ep-banner">
          建议 {{ due }} 复习「{{
            titles[groups[0].id]
          }}」。请在复习计划中核对考期和可用时段，确认后再更新。
        </p>
        <footer>
          <RouterLink class="plan-link" to="/plan" @click="viewPlan"
            >查看复习计划 <span aria-hidden="true">→</span></RouterLink
          >
          <RouterLink :to="resultLink(task.courseId, paper.id)" @click="close"
            >完整答卷</RouterLink
          ><button @click="close">完成并返回</button
          ><button
            v-if="wrong.length"
            class="primary"
            @click="
              analysis = true;
              index = 0;
            "
          >
            查看错题解析（{{ wrong.length }}）
          </button>
        </footer>
      </template></template
    >
    <template v-else-if="paper && question">
      <div class="ep-card-head">
        <b>单选题 {{ index + 1 }} / {{ paper.questions.length }}</b
        >{{ task?.title }}
      </div>
      <KnowledgeText :text="question.stem" />
      <label
        v-for="opt in question.options"
        :key="opt.id"
        class="choice"
        :class="{ picked: answers[question.id] === opt.id }"
        ><input
          v-model="answers[question.id]"
          :disabled="busy"
          type="radio"
          :value="opt.id"
          @change="submitKey = ''" /><b>{{ opt.id }}</b
        ><KnowledgeText :text="opt.text"
      /></label>
      <footer>
        <button
          v-for="(item, n) in paper.questions"
          :key="item.id"
          :class="{ primary: n === index }"
          @click="index = n"
        >
          {{ n + 1 }}{{ answers[item.id] ? " ✓" : "" }}</button
        ><button v-if="index" @click="index--">上一题</button
        ><button
          v-if="index + 1 < paper.questions.length"
          class="primary"
          @click="index++"
        >
          下一题</button
        ><button
          v-else
          class="primary"
          :disabled="busy || paper.questions.some((q) => !answers[q.id])"
          @click="submit"
        >
          {{ busy ? "提交中…" : "提交答卷" }}
        </button>
      </footer>
    </template>
    <template v-else-if="authorization && task">
      <p role="status">
        {{
          authorization === "needed"
            ? "开启 AI 智能学习服务后可继续测验，也可以跳过本次测验。"
            : "出题授权已生效，可以继续本次测验。"
        }}
      </p>
      <footer>
        <button @click="close">跳过测验</button>
        <RouterLink
          v-if="consentCourses.length"
          to="/consents"
          class="ep-button"
          @click="close"
          >管理模型授权</RouterLink
        >
        <ConsentAction
          v-if="authorization === 'needed'"
          ref="consentAction"
          class="primary"
          purpose="assessment_generation"
          :courses="consentCourses"
          :request-key="JSON.stringify([task.taskKey, retryKnowledgePoint])"
          action="继续出题"
          @granted="authorization = 'granted'"
          @proceed="resumeQuiz"
          >前往授权</ConsentAction
        >
        <button v-else class="primary" @click="resumeQuiz">继续出题</button>
      </footer>
    </template>
    <template v-else
      ><p role="status">
        {{ busy ? "正在根据本次学习资料出题…" : "可关闭此窗口，稍后重试。" }}
      </p>
      <small>关闭后可在诊断测评中查看已生成的题目。</small>
      <footer>
        <button @click="close">跳过测验</button
        ><button v-if="task && !busy" @click="resumeQuiz">重新出题</button>
      </footer></template
    >
  </dialog>
</template>
<style scoped>
.quiz {
  width: min(664px, 94vw);
  max-height: 88dvh;
  overflow: auto;
  padding: 24px 28px;
  margin: auto;
  color: var(--ink);
  background: var(--surface);
  border: 1px solid var(--line);
  box-shadow: 0 18px 72px #12233b33;
  line-height: 1.7;
}
.quiz:not([open]) {
  display: none;
}
.quiz[open] {
  display: grid;
  gap: 14px;
  grid-template-columns: minmax(0, 1fr);
}
.plan-link {
  margin-right: auto;
  white-space: nowrap;
}
.quiz::backdrop {
  background: #10203a55;
}
header,
footer {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
footer,
.choice,
.score,
.point {
  display: flex;
  gap: 12px;
  align-items: center;
}
footer {
  border: 0;
  border-top: 1px solid var(--line);
  padding: 18px 0 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.choice {
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.choice small {
  margin-left: auto;
  white-space: nowrap;
}
label.choice {
  cursor: pointer;
}
.picked {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 7%, transparent);
}
.right {
  border-color: #45ad89;
  background: #34ab7715;
}
.bad {
  border-color: #d56c66;
  background: #d56c6615;
}
.score strong,
.score span {
  display: grid;
  place-items: center;
  border-radius: 50%;
}
.score strong {
  background: conic-gradient(var(--accent) var(--percent), var(--line) 0);
  padding: 7px;
}
.score span {
  background: var(--surface);
  width: 90px;
  height: 90px;
  font-size: 18px;
  white-space: nowrap;
  color: var(--accent);
}
.point {
  flex-wrap: wrap;
}
.point progress {
  flex: 1;
  min-width: 70px;
  accent-color: var(--accent);
}
.point span:first-child {
  width: 35%;
}
</style>
