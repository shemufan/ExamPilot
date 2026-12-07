<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { apiClient, mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { useCourses } from "../../workspace/courses";
import { activeMode } from "../../workspace/preferences";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";
import { getJob } from "../materials/data";
import {
  generateAssessment,
  getAssessment,
  getAssessmentResult,
  listMastery,
  saveSelfAssessment,
  setDiagnosticDecision,
  submitAssessment,
  submitQuestionFeedback,
} from "./api";
import { chooseDemo, demoAttempts, questionsByCourse, scoreDemo } from "./demo";

type Schema = components["schemas"];
const { selected, refresh, error: courseError } = useCourses();
const router = useRouter();
const status = ref<"intro" | "answering" | "result">("intro");
const answers = ref<Record<string, number>>({});
type Attempt = { status: typeof status.value; answers: Record<string, number> };
const attempts = browserState<Record<string, Attempt>>(
  "ep-demo-attempts",
  {},
  mockEnabled ? "sessionStorage" : undefined,
);
const attemptKey = computed(
  () => (selected.value?.id ?? "") + ":" + activeMode.value,
);
const remoteList = ref<Schema["AssessmentSummary"][]>([]);
const remoteAssessment = ref<Schema["Assessment"] | null>(null);
const remoteAnswers = ref<Record<string, Schema["OptionId"]>>({});
const remoteResult = ref<Schema["AssessmentResult"] | null>(null);
const remoteMastery = ref<Schema["Mastery"][]>([]);
const selfScores = ref<Record<string, string>>({});
const feedbackReasons = ref<Record<string, string>>({});
const generateKind = ref<Schema["AssessmentKind"]>("diagnostic");
const generateCount = ref(5);
const pendingJobId = ref("");
const pendingJobStatus = ref("");
const remoteBusy = ref(false);
const remoteNotice = ref("");
const remoteError = ref("");
const loading = ref(false);
const reload = ref(0);
const title = computed(
  () =>
    ({ focus: "阶段诊断", fragment: "快速测验", sprint: "最终诊断" })[
      activeMode.value
    ],
);
const questions = computed(() =>
  (questionsByCourse[selected.value?.id ?? ""] ?? []).slice(
    0,
    activeMode.value === "fragment" ? 2 : 3,
  ),
);
const result = computed(() => scoreDemo(questions.value, answers.value));
const allRemoteAnswered = computed(
  () =>
    remoteAssessment.value !== null &&
    remoteAssessment.value.questions.length > 0 &&
    remoteAssessment.value.questions.every((q) =>
      Boolean(remoteAnswers.value[q.id]),
    ),
);

function formatError(cause: unknown, fallback: string) {
  if (cause instanceof ApiError) return `${cause.code} · ${cause.message}`;
  return cause instanceof Error ? cause.message : fallback;
}

onMounted(refresh);
watch(
  attemptKey,
  (key) => {
    const saved = attempts.value[key];
    status.value = saved?.status ?? "intro";
    answers.value = { ...saved?.answers };
    remoteResult.value = null;
    remoteAssessment.value = null;
    remoteAnswers.value = {};
  },
  { immediate: true },
);
watch(
  [status, answers],
  () => {
    if (mockEnabled && selected.value)
      attempts.value[attemptKey.value] = {
        status: status.value,
        answers: { ...answers.value },
      };
  },
  { deep: true },
);
watch(
  [() => selected.value?.id, reload],
  async ([id], _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    if (mockEnabled || !id) return;
    loading.value = true;
    remoteError.value = "";
    remoteList.value = [];
    remoteMastery.value = [];
    try {
      const [data, masteryItems] = await Promise.all([
        apiClient.get<Schema["AssessmentList"]>(
          "/courses/" + encodeURIComponent(id) + "/assessments",
        ),
        listMastery(id).catch(() => []),
      ]);
      if (!active) return;
      remoteList.value = data.items;
      remoteMastery.value = masteryItems;
      const nextScores: Record<string, string> = {};
      for (const item of masteryItems) {
        nextScores[item.knowledgePointId] =
          item.selfAssessment === null ? "" : String(item.selfAssessment);
      }
      selfScores.value = nextScores;
    } catch (cause) {
      if (active) remoteError.value = formatError(cause, "测评服务暂不可用。");
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);

watch(pendingJobId, (jobId, _, onCleanup) => {
  let active = true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
  });
  pendingJobStatus.value = "";
  if (!jobId || mockEnabled) return;
  async function tick() {
    try {
      const job = await getJob(jobId);
      if (!active) return;
      pendingJobStatus.value = `${job.status}（${job.stage}）`;
      if (job.status === "pending" || job.status === "running") {
        timer = setTimeout(tick, 2000);
        return;
      }
      pendingJobId.value = "";
      if (job.status === "succeeded" && job.result?.type === "assessment") {
        remoteNotice.value = "新测评已生成，可直接开始作答。";
        reload.value++;
        await openAssessment(job.result.assessmentId);
      } else if (job.status === "failed" || job.status === "cancelled") {
        remoteError.value = `测评生成${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
      }
    } catch (cause) {
      if (active) remoteError.value = formatError(cause, "无法获取生成进度。");
    }
  }
  void tick();
});

async function saveRemoteDecision(
  decision: Schema["DiagnosticDecisionRequest"]["decision"],
) {
  if (!selected.value || remoteBusy.value) return;
  remoteBusy.value = true;
  remoteError.value = "";
  remoteNotice.value = "";
  try {
    const res = await setDiagnosticDecision(
      selected.value.id,
      selected.value.revision,
      decision,
    );
    await refresh();
    remoteNotice.value = `已保存诊断选择：${decisionLabels[res.diagnosticDecision]}（不阻断学习或计划生成）。`;
    if (decision === "deferred" || decision === "skipped") {
      void router.push("/learning");
    }
  } catch (cause) {
    remoteError.value = formatError(cause, "保存诊断选择失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function handleGenerateAssessment() {
  if (!selected.value || remoteBusy.value) return;
  remoteBusy.value = true;
  remoteError.value = "";
  remoteNotice.value = "";
  try {
    const receipt = await generateAssessment(
      selected.value.id,
      generateKind.value,
      Number(generateCount.value),
      crypto.randomUUID(),
    );
    pendingJobId.value = receipt.jobId;
    remoteNotice.value = `已提交出题任务 ${receipt.jobId}，正在后台生成…`;
  } catch (cause) {
    remoteError.value = formatError(cause, "提交出题任务失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function openAssessment(id: string) {
  const courseId = selected.value?.id;
  remoteError.value = "";
  remoteResult.value = null;
  remoteAnswers.value = {};
  try {
    const data = await getAssessment(id);
    if (courseId === selected.value?.id) remoteAssessment.value = data;
  } catch (cause) {
    if (courseId === selected.value?.id)
      remoteError.value = formatError(cause, "无法加载试卷内容。");
  }
}

async function handleSubmitRemote() {
  if (!remoteAssessment.value || !allRemoteAnswered.value || remoteBusy.value)
    return;
  remoteBusy.value = true;
  remoteError.value = "";
  remoteNotice.value = "";
  try {
    const payloadAnswers: Schema["Answer"][] =
      remoteAssessment.value.questions.map((q) => ({
        questionId: q.id,
        optionId: remoteAnswers.value[q.id],
      }));
    const res = await submitAssessment(
      remoteAssessment.value.id,
      payloadAnswers,
      crypto.randomUUID(),
    );
    remoteAssessment.value = null;
    remoteResult.value = res;
    remoteNotice.value = "答卷已提交并更新测量指标，当前正式计划保持不变。";
    reload.value++;
  } catch (cause) {
    remoteError.value = formatError(cause, "交卷失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function openResult(id: string) {
  const courseId = selected.value?.id;
  remoteError.value = "";
  remoteResult.value = null;
  remoteAssessment.value = null;
  try {
    const data = await getAssessmentResult(id);
    if (courseId === selected.value?.id) remoteResult.value = data;
  } catch (cause) {
    if (courseId === selected.value?.id)
      remoteError.value = formatError(cause, "暂时无法查看结果。");
  }
}

async function handleQuestionFeedback(questionId: string) {
  if (!remoteResult.value || remoteBusy.value) return;
  const reason = feedbackReasons.value[questionId]?.trim();
  if (!reason) return;
  remoteBusy.value = true;
  remoteError.value = "";
  try {
    const res = await submitQuestionFeedback(
      remoteResult.value.assessmentId,
      questionId,
      reason,
      crypto.randomUUID(),
    );
    remoteResult.value = res.result;
    feedbackReasons.value[questionId] = "";
    remoteNotice.value = "已提交问题题反馈并重算有效得分。";
  } catch (cause) {
    remoteError.value = formatError(cause, "反馈提交失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function handleSaveSelfAssessment(
  item: Schema["Mastery"],
  clear = false,
) {
  if (remoteBusy.value) return;
  const raw = selfScores.value[item.knowledgePointId]?.trim() ?? "";
  const parsed = clear || raw === "" ? null : Number(raw);
  if (
    parsed !== null &&
    (!Number.isFinite(parsed) || parsed < 0 || parsed > 100)
  ) {
    remoteError.value = "自评分须在 0 至 100 之间。";
    return;
  }
  remoteBusy.value = true;
  remoteError.value = "";
  try {
    const res = await saveSelfAssessment(
      item.knowledgePointId,
      item.revision,
      parsed,
    );
    remoteNotice.value = res.planImpact.reviewSuggested
      ? `自评已保存；建议检查计划：${res.planImpact.reasons.join("；")}`
      : "自评已保存。";
    reload.value++;
  } catch (cause) {
    remoteError.value = formatError(cause, "保存自评失败。");
  } finally {
    remoteBusy.value = false;
  }
}

const assessmentKinds: Record<Schema["AssessmentKind"], string> = {
  diagnostic: "诊断测评",
  retest: "复测",
};
const decisionLabels: Record<Schema["DiagnosticDecision"], string> = {
  undecided: "尚未选择",
  deferred: "已暂缓",
  skipped: "已跳过",
  participating: "进行中",
  completed: "已完成",
};
function retake() {
  answers.value = {};
  status.value = "answering";
}
function decide(decision: "deferred" | "skipped" | "participating") {
  if (!selected.value || !mockEnabled) return;
  chooseDemo(selected.value.id, decision);
  if (decision === "participating") status.value = "answering";
  else void router.push("/learning");
}
function submit() {
  if (
    !selected.value ||
    !mockEnabled ||
    !result.value ||
    status.value !== "answering"
  )
    return;
  demoAttempts[selected.value.id] = {
    decision: "completed",
    measuredScore: result.value.score,
  };
  status.value = "result";
}
</script>

<template>
  <section aria-labelledby="assessment-title">
    <h1 id="assessment-title">诊断测评</h1>
    <p class="intro">
      {{ selected?.name ?? "暂无课程" }} · {{ title }}。诊断可暂缓或跳过。
    </p>
    <p v-if="courseError" class="ep-error" role="alert">{{ courseError }}</p>

    <template v-if="!mockEnabled">
      <p v-if="loading" role="status">正在加载测评与掌握度…</p>
      <p v-if="pendingJobStatus" role="status">
        出题任务状态 · {{ pendingJobStatus }}
      </p>
      <p v-if="remoteNotice" role="status">{{ remoteNotice }}</p>
      <p v-if="remoteError" class="ep-error" role="alert">
        {{ remoteError }}
        <button type="button" @click="reload++">重试</button>
      </p>

      <article v-if="selected" class="ep-card ep-fields">
        <h2>
          诊断参与选择 · 当前状态：{{
            decisionLabels[selected.diagnosticDecision]
          }}
        </h2>
        <div class="ep-actions">
          <button
            type="button"
            :disabled="remoteBusy"
            @click="saveRemoteDecision('deferred')"
          >
            先阅读资料（暂缓）
          </button>
          <button
            type="button"
            :disabled="remoteBusy"
            @click="saveRemoteDecision('skipped')"
          >
            暂不参加（跳过）
          </button>
          <button
            type="button"
            :disabled="remoteBusy"
            @click="saveRemoteDecision('undecided')"
          >
            重置选择
          </button>
        </div>
        <form class="ep-actions" @submit.prevent="handleGenerateAssessment">
          <select v-model="generateKind" class="ep-control">
            <option value="diagnostic">诊断测评</option>
            <option value="retest">复测</option>
          </select>
          <input
            v-model.number="generateCount"
            type="number"
            min="1"
            max="20"
            class="ep-control"
            aria-label="题量"
          />
          <button class="primary" type="submit" :disabled="remoteBusy">
            生成新测评
          </button>
          <RouterLink to="/consents">模型授权</RouterLink>
        </form>
      </article>

      <form
        v-if="remoteAssessment"
        class="ep-card"
        @submit.prevent="handleSubmitRemote"
      >
        <h2>
          正在作答 · {{ assessmentKinds[remoteAssessment.kind] }}（{{
            remoteAssessment.questionCount
          }}
          题）
        </h2>
        <fieldset
          v-for="question in remoteAssessment.questions"
          :key="question.id"
          class="ep-fieldset"
        >
          <legend>{{ question.stem }}</legend>
          <ul class="ep-list">
            <li v-for="option in question.options" :key="option.id">
              <label>
                <input
                  v-model="remoteAnswers[question.id]"
                  type="radio"
                  :name="question.id"
                  :value="option.id"
                />
                {{ option.id }}. {{ option.text }}
              </label>
            </li>
          </ul>
        </fieldset>
        <div class="ep-actions">
          <button
            class="primary"
            type="submit"
            :disabled="remoteBusy || !allRemoteAnswered"
          >
            提交答卷
          </button>
          <button type="button" @click="remoteAssessment = null">取消</button>
        </div>
      </form>

      <article v-if="remoteResult" class="ep-card ep-fields">
        <h2>
          测评结果 · 得分 {{ remoteResult.score ?? "待评估" }}（{{
            remoteResult.correctCount
          }}
          / {{ remoteResult.validQuestionCount }}）
        </h2>
        <p class="ep-hint">本次交卷仅记录测量结果，不自动改写当前正式计划。</p>
        <ul class="ep-list">
          <li
            v-for="qr in remoteResult.questionResults"
            :key="qr.questionId"
            class="ep-card ep-fields"
          >
            <div>
              已选 {{ qr.selectedOptionId }} · 正确 {{ qr.correctOptionId }} ·
              <strong>{{
                qr.isCorrect === null
                  ? "待复核/排除计分"
                  : qr.isCorrect
                    ? "正确"
                    : "错误"
              }}</strong>
            </div>
            <p>{{ qr.explanation }}</p>
            <div v-for="source in qr.sources" :key="source.chunkId">
              <RouterLink
                v-if="source.valid"
                :to="{
                  path: '/learning',
                  query: { material: source.materialId, page: source.page },
                }"
                >{{ source.fileName }} · P.{{ source.page }}</RouterLink
              >
              <span v-else>来源已失效 · P.{{ source.page }}</span>
            </div>
            <div v-if="qr.validity === 'valid'" class="ep-actions">
              <input
                v-model="feedbackReasons[qr.questionId]"
                class="ep-control"
                placeholder="题目有歧义？填写原因反馈"
              />
              <button
                type="button"
                :disabled="
                  remoteBusy || !feedbackReasons[qr.questionId]?.trim()
                "
                @click="handleQuestionFeedback(qr.questionId)"
              >
                反馈问题题
              </button>
            </div>
          </li>
        </ul>
      </article>

      <div class="ep-grid">
        <article class="ep-card">
          <h2>测评历史</h2>
          <p v-if="!remoteList.length && !remoteError && !loading">
            暂无可查看测评。
          </p>
          <ul class="ep-list">
            <li v-for="item in remoteList" :key="item.id">
              {{ assessmentKinds[item.kind] ?? item.kind }} ·
              {{ item.questionCount }} 题 · {{ item.status }}
              <button
                v-if="item.status === 'ready'"
                type="button"
                @click="openAssessment(item.id)"
              >
                开始作答
              </button>
              <button
                v-if="item.status === 'submitted'"
                type="button"
                @click="openResult(item.id)"
              >
                查看结果
              </button>
            </li>
          </ul>
        </article>

        <article class="ep-card">
          <h2>知识点掌握与自评（CR-04）</h2>
          <p v-if="!remoteMastery.length && !loading">暂无掌握记录。</p>
          <ul class="ep-list">
            <li
              v-for="item in remoteMastery"
              :key="item.knowledgePointId"
              class="ep-card ep-fields"
            >
              <div>
                知识点 {{ item.knowledgePointId }} · 测验均分：{{
                  item.measuredScore ?? "未测量"
                }}
                · 当前自评：{{ item.selfAssessment ?? "未自评" }} · 规划依据：{{
                  item.planningBasis
                }}
              </div>
              <div class="ep-actions">
                <input
                  v-model="selfScores[item.knowledgePointId]"
                  type="number"
                  min="0"
                  max="100"
                  class="ep-control"
                  placeholder="自评 0-100"
                />
                <button
                  type="button"
                  :disabled="remoteBusy"
                  @click="handleSaveSelfAssessment(item)"
                >
                  保存自评
                </button>
                <button
                  v-if="item.selfAssessment !== null"
                  type="button"
                  :disabled="remoteBusy"
                  @click="handleSaveSelfAssessment(item, true)"
                >
                  清除自评
                </button>
              </div>
            </li>
          </ul>
        </article>
      </div>
    </template>

    <article
      v-else-if="selected && questions.length && status === 'intro'"
      class="ep-card"
    >
      <h2>{{ title }}</h2>
      <p>
        {{ questions.length }} 道演示题 · 约
        {{ questions.length === 2 ? 3 : 5 }} 分钟
      </p>
      <p v-if="demoAttempts[selected.id]?.decision === 'deferred'">
        已暂缓诊断，可先阅读资料，随时回来参加。
      </p>
      <p v-else-if="demoAttempts[selected.id]?.decision === 'skipped'">
        本次已跳过，仍可再次参加。
      </p>
      <div class="ep-actions">
        <button type="button" @click="decide('deferred')">先阅读资料</button>
        <button type="button" @click="decide('skipped')">暂不参加</button>
        <button class="primary" type="button" @click="decide('participating')">
          参加{{ title }}
        </button>
      </div>
    </article>
    <form
      v-else-if="mockEnabled && status === 'answering'"
      class="ep-card"
      @submit.prevent="submit"
    >
      <fieldset
        v-for="question in questions"
        :key="question.id"
        class="ep-fieldset"
      >
        <legend>{{ question.stem }}</legend>
        <ul class="ep-list">
          <li v-for="(option, index) in question.options" :key="option">
            <label
              ><input
                v-model="answers[question.id]"
                type="radio"
                :name="question.id"
                :value="index"
              />
              {{ option }}</label
            >
          </li>
        </ul>
      </fieldset>
      <button class="primary" type="submit" :disabled="!result">
        提交测评
      </button>
      <button type="button" @click="status = 'intro'">
        返回说明（保留作答）
      </button>
    </form>
    <article v-else-if="mockEnabled && result && selected" class="ep-card">
      <h2>诊断结果 · {{ result.score }} 分</h2>
      <p>
        答对 {{ result.correct }} /
        {{ questions.length }} 题。本次测量已记录，当前计划仍继续使用。
      </p>
      <ul class="ep-list">
        <li v-for="question in questions" :key="question.id">
          <strong>{{ question.stem }}</strong>
          <div>
            作答：{{ question.options[answers[question.id] ?? -1] }} ·
            正确答案：{{ question.options[question.answer] }}
          </div>
          <RouterLink
            :to="{
              path: '/learning',
              query: { material: selected.id + '-sample', page: question.page },
            }"
            >查看示例页 P.{{ question.page }}</RouterLink
          >
        </li>
      </ul>
      <div class="ep-actions">
        <RouterLink class="ep-button primary" to="/learning"
          >开始复习</RouterLink
        >
        <button type="button" @click="retake">重新参加</button>
      </div>
    </article>
    <p v-else>当前课程暂无演示测评。</p>
  </section>
</template>
