<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { apiClient, mockEnabled } from "../../api";
import { useCourses } from "../../workspace/courses";
import { activeMode } from "../../workspace/preferences";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";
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
const remoteResult = ref<Schema["AssessmentResult"] | null>(null);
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
onMounted(refresh);
watch(
  attemptKey,
  (key) => {
    const saved = attempts.value[key];
    status.value = saved?.status ?? "intro";
    answers.value = { ...saved?.answers };
    remoteResult.value = null;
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
    try {
      const data = await apiClient.get<Schema["AssessmentList"]>(
        "/courses/" + encodeURIComponent(id) + "/assessments",
      );
      if (active) remoteList.value = data.items;
    } catch (cause) {
      if (active)
        remoteError.value =
          cause instanceof Error ? cause.message : "测评服务暂不可用。";
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);
async function openResult(id: string) {
  const courseId = selected.value?.id;
  remoteError.value = "";
  remoteResult.value = null;
  try {
    const data = await apiClient.get<Schema["AssessmentResult"]>(
      "/assessments/" + encodeURIComponent(id) + "/results",
    );
    if (courseId === selected.value?.id) remoteResult.value = data;
  } catch (cause) {
    if (courseId === selected.value?.id)
      remoteError.value =
        cause instanceof Error ? cause.message : "暂时无法查看结果。";
  }
}
const assessmentKinds: Record<Schema["AssessmentKind"], string> = {
  diagnostic: "诊断测评",
  retest: "复测",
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
    <article v-if="!mockEnabled" class="ep-card">
      <h2>测评历史</h2>
      <p v-if="loading" role="status">正在加载测评…</p>
      <p v-if="remoteError" class="ep-error" role="alert">
        {{ remoteError }} <button type="button" @click="reload++">重试</button>
      </p>
      <p v-if="!remoteList.length && !remoteError && !loading">
        暂无可查看测评。
      </p>
      <ul class="ep-list">
        <li v-for="item in remoteList" :key="item.id">
          {{ assessmentKinds[item.kind] ?? item.kind }} ·
          {{ item.questionCount }} 题
          <button
            v-if="item.status === 'submitted'"
            type="button"
            @click="openResult(item.id)"
          >
            查看结果
          </button>
        </li>
      </ul>
      <p v-if="remoteResult">
        得分 {{ remoteResult.score ?? "待评估" }} ·
        {{ remoteResult.correctCount }} / {{ remoteResult.validQuestionCount }}
      </p>
    </article>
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
