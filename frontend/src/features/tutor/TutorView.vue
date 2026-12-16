<script setup lang="ts">
import {
  ChatDotRound,
  CircleCheck,
  Document,
  Position,
  User,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import AppSelect from "../../components/AppSelect.vue";
import TextHighlight from "../../components/TextHighlight.vue";
import type { components } from "../../types/api.generated";
import { useCourses } from "../../workspace/courses";
import { formatUserError } from "../../workspace/jobPresentation";
import { findActiveConsent } from "../consents/data";
import { useRouter } from "vue-router";
import { useDraftGuard } from "../../workspace/useDraftGuard";
import ConsentAction from "../consents/ConsentAction.vue";
import {
  cancelJob,
  notifyJobSubmitted,
  getJob,
  listMaterials,
  listPages,
  retryJob,
  searchCourseSources,
} from "../materials/data";
import { createCourseQuestion, getCourseQuestion } from "./api";
import { useSession } from "../../workspace/session";
import {
  useSavedTurns,
  type AnswerSection,
  type HistoryTurn,
  type Evidence,
} from "./savedTurns";
import { findEvidenceMatch } from "./search";

type Schema = components["schemas"];

const {
  courses,
  selected,
  refresh,
  error: courseError,
  loading,
} = useCourses();
const tutorMode = ref<"search" | "qa">("search");
const query = ref("");
const tutorRouter = useRouter();
const qaConsent = ref<InstanceType<typeof ConsentAction>>();
useDraftGuard(
  () => !!query.value.trim(),
  "当前问题还未发送，确定放弃并离开吗？",
);
const promptExample = computed(() => {
  const course = selected.value?.name ?? "";
  const ask = tutorMode.value === "qa";
  if (course.includes("操作系统"))
    return ask ? "例如，进程同步和互斥有什么区别？" : "例如，进程同步、信号量";
  if (course.includes("网络"))
    return ask ? "例如，滑动窗口如何控制流量？" : "例如，滑动窗口、拥塞控制";
  return ask
    ? "例如，第一章的核心概念之间有什么联系？"
    : "输入讲义中的术语、章节名或原句";
});
const messages = ref<HTMLElement | null>(null);
const history = ref<HistoryTurn[]>([]);
const suggestions = computed(() => {
  if (!mockEnabled) return [];
  if (selected.value?.id === "os") return ["信号量", "进程同步", "银行家算法"];
  if (selected.value?.id === "cn") return ["滑动窗口", "拥塞控制", "累计确认"];
  return [];
});
async function keepLatestVisible() {
  await nextTick();
  messages.value?.scrollTo({ top: messages.value.scrollHeight });
}
const submitted = ref("");
const submittedMode = ref<"search" | "qa">("search");
const evidence = ref<Evidence[]>([]);
const answerParts = ref<AnswerSection[]>([]);
const limitations = ref<string[]>([]);
const total = ref(0);
const turnId = ref(crypto.randomUUID() as string);
const currentTurn = computed<HistoryTurn>(() => ({
  id: turnId.value,
  mode: submittedMode.value,
  question: submitted.value,
  evidence: evidence.value,
  answerParts: answerParts.value,
  limitations: limitations.value,
}));
const { user } = useSession();
const {
  saved,
  warning,
  refresh: refreshSaved,
  change,
  savedLabel,
  autoSave,
  toggleAutoSave,
  saveResult,
} = useSavedTurns(
  () => (mockEnabled ? "demo" : user.value?.id),
  () => selected.value?.id,
);
const library = ref<HTMLDialogElement>();
const libraryMode = ref<"search" | "qa">("search");
const stored = computed(() =>
  saved.value.filter((t) => t.mode === libraryMode.value),
);
function showLibrary() {
  refreshSaved();
  libraryMode.value = tutorMode.value;
  library.value?.showModal();
}
function viewTurn(turn: HistoryTurn) {
  if (busy.value) return;
  if (turn.id !== turnId.value) {
    archiveCurrentTurn(turn.question, turn.mode);
    history.value = history.value.filter((t) => t.id !== turn.id);
    clearPollTimer();
    generation++;
    activeJob.value = null;
    activeQuestionId.value = "";
    pendingQuestionKey = null;
    error.value = "";
    consentHint.value = false;
    turnId.value = turn.id;
    submitted.value = turn.question;
    tutorMode.value = submittedMode.value = turn.mode;
    evidence.value = turn.evidence;
    total.value = turn.evidence.length;
    answerParts.value = turn.answerParts;
    limitations.value = turn.limitations;
  }
  library.value?.close();
  void nextTick(() =>
    messages.value
      ?.querySelector<HTMLElement>(".current-question")
      ?.scrollIntoView({ block: "nearest" }),
  );
}
function removeTurn(id: string) {
  if (saved.value.some((t) => t.id === id)) {
    if (!window.confirm("同时删除本机保存的这条记录？") || !change(id)) return;
  }
  history.value = history.value.filter((t) => t.id !== id);
  if (turnId.value === id) {
    const previous = history.value;
    clearConversation();
    history.value = previous;
  }
}
const busy = ref(false);
const starting = computed(
  () =>
    !!selected.value &&
    !history.value.length &&
    !submitted.value &&
    !busy.value,
);
const error = ref("");
const activeJob = ref<Schema["Job"] | null>(null);
const activeQuestionId = ref("");
const route = useRoute();
const consentHint = ref(false);
const qaConsentReady = ref<boolean | null>(null);
let generation = 0;
let pollTimer: ReturnType<typeof setTimeout> | undefined;
let pendingQuestionKey: { signature: string; key: string } | null = null;

const jobStageLabels: Record<string, string> = {
  retrieve_sources: "正在检索课程资料依据",
  generate_answer: "正在生成带引用答复",
  publish_answer: "正在整理并发布答复",
};

function clearPollTimer() {
  if (pollTimer !== undefined) {
    clearTimeout(pollTimer);
    pollTimer = undefined;
  }
}

function formatError(cause: unknown, fallback: string) {
  return formatUserError(cause, fallback);
}

function mapSourceRefs(refs: Schema["SourceRef"][]): Evidence[] {
  return refs.map((item) => ({
    key: item.chunkId,
    text: "",
    materialId: item.materialId,
    fileName: item.fileName,
    page: item.page,
    valid: item.valid,
  }));
}

function collectSourcesFromAnswer(parts: AnswerSection[]): Evidence[] {
  const seen = new Set<string>();
  const collected: Evidence[] = [];
  for (const part of parts) {
    for (const item of part.sources) {
      if (seen.has(item.key)) continue;
      seen.add(item.key);
      collected.push(item);
    }
  }
  return collected;
}

onMounted(refresh);
watch(
  () => selected.value?.id,
  () => {
    generation++;
    clearPollTimer();
    pendingQuestionKey = null;
    query.value = "";
    history.value = [];
    submitted.value = "";
    evidence.value = [];
    answerParts.value = [];
    limitations.value = [];
    total.value = 0;
    busy.value = false;
    error.value = "";
    activeJob.value = null;
    activeQuestionId.value = "";
    consentHint.value = false;
  },
  { flush: "sync" },
);
watch(
  [() => selected.value?.id, tutorMode],
  async ([courseId, mode]) => {
    if (mockEnabled || mode !== "qa" || !courseId) {
      qaConsentReady.value = null;
      return;
    }
    try {
      const consent = await findActiveConsent("course_question", [courseId]);
      if (selected.value?.id === courseId && tutorMode.value === "qa") {
        qaConsentReady.value = Boolean(consent);
      }
    } catch {
      if (selected.value?.id === courseId && tutorMode.value === "qa") {
        qaConsentReady.value = null;
      }
    }
  },
  { immediate: true },
);

function clearConversation() {
  turnId.value = crypto.randomUUID();
  generation++;
  clearPollTimer();
  pendingQuestionKey = null;
  history.value = [];
  submitted.value = "";
  evidence.value = [];
  answerParts.value = [];
  limitations.value = [];
  total.value = 0;
  busy.value = false;
  error.value = "";
  activeJob.value = null;
  activeQuestionId.value = "";
  consentHint.value = false;
}

onUnmounted(() => {
  generation++;
  clearPollTimer();
});

async function pollCourseQuestionJob(
  jobId: string,
  fallbackQuestionId: string,
  token: number,
) {
  clearPollTimer();
  try {
    const job = await getJob(jobId);
    if (token !== generation) return;
    activeJob.value = job;
    if (job.status === "pending" || job.status === "running") {
      pollTimer = setTimeout(() => {
        void pollCourseQuestionJob(jobId, fallbackQuestionId, token);
      }, 1200);
      return;
    }
    if (job.status === "succeeded") {
      if (job.result.type !== "course_question") {
        error.value = "找不到此课程问答的结果。";
        busy.value = false;
        return;
      }
      const questionId = job.result.questionId ?? fallbackQuestionId;
      const answer = await getCourseQuestion(questionId);
      if (token !== generation) return;
      submitted.value = answer.question;
      const mappedParts: AnswerSection[] = answer.answerParts.map((part) => ({
        type: part.type,
        text: part.text,
        highlights: part.highlights ?? [],
        sources: mapSourceRefs(part.sources),
      }));
      answerParts.value = mappedParts;
      limitations.value = answer.limitations;
      evidence.value = collectSourcesFromAnswer(mappedParts);
      pendingQuestionKey = null;
      activeJob.value = null;
      saveResult(currentTurn.value);
      busy.value = false;
      void keepLatestVisible();
      return;
    }
    if (job.status === "cancelled") {
      error.value = "本次问答任务已取消。";
      busy.value = false;
      void keepLatestVisible();
      return;
    }
    error.value =
      job.error?.message || "课程问答处理失败，可稍后重试或切换为原文检索。";
    busy.value = false;
    void keepLatestVisible();
  } catch (cause) {
    if (token !== generation) return;
    error.value = formatError(cause, "无法查询问答任务进度。");
    busy.value = false;
    void keepLatestVisible();
  }
}

watch(
  [() => route.query.job, () => route.query.answer, () => selected.value?.id],
  ([job, answer, course]) => {
    if (
      mockEnabled ||
      typeof job !== "string" ||
      answer !== "1" ||
      !course ||
      (route.query.course && route.query.course !== course)
    )
      return;
    clearConversation();
    submitted.value = "课程问答";
    submittedMode.value = "qa";
    tutorMode.value = "qa";
    busy.value = true;
    void pollCourseQuestionJob(job, "", generation);
  },
  { immediate: true, flush: "post" },
);

function sendGranted() {
  qaConsentReady.value = true;
  consentHint.value = false;
  void ask();
}
function consentGranted() {
  qaConsentReady.value = true;
  consentHint.value = false;
  if (!query.value && submittedMode.value === "qa" && error.value) {
    query.value = submitted.value;
    error.value = "";
  }
}

async function handleCancelQaJob() {
  const job = activeJob.value;
  if (!job || mockEnabled) return;
  const token = generation;
  try {
    clearPollTimer();
    const cancelled = await cancelJob(job.jobId, crypto.randomUUID());
    if (token !== generation) return;
    activeJob.value = cancelled;
    error.value = "本次问答任务已取消。";
    busy.value = false;
  } catch (cause) {
    if (token === generation) {
      error.value = formatError(cause, "取消问答任务失败。");
    }
  }
}

async function handleRetryQaJob() {
  const job = activeJob.value;
  if (!job || !job.canRetry || mockEnabled) return;
  const token = ++generation;
  busy.value = true;
  error.value = "";
  try {
    const receipt = await retryJob(job.jobId, crypto.randomUUID());
    if (token !== generation) return;
    notifyJobSubmitted();
    activeQuestionId.value = receipt.resourceId ?? activeQuestionId.value;
    void pollCourseQuestionJob(
      receipt.jobId,
      receipt.resourceId ?? activeQuestionId.value,
      token,
    );
  } catch (cause) {
    if (token === generation) {
      error.value = formatError(cause, "重试问答任务失败。");
      busy.value = false;
    }
  }
}

function archiveCurrentTurn(nextText: string, nextMode: "search" | "qa") {
  if (
    submitted.value &&
    !error.value &&
    (submitted.value !== nextText || submittedMode.value !== nextMode)
  ) {
    history.value = [...history.value, currentTurn.value].slice(-12);
  }
}

async function ask(append = false) {
  const courseId = selected.value?.id;
  const text = append ? submitted.value : query.value.trim();
  const mode = mockEnabled ? "search" : tutorMode.value;
  if (!courseId || !text || busy.value) return;
  if (mode === "qa" && qaConsentReady.value === false && qaConsent.value) {
    qaConsent.value.open();
    return;
  }
  const token = ++generation;
  clearPollTimer();
  busy.value = true;
  consentHint.value = false;
  if (!append) {
    archiveCurrentTurn(text, mode);
    turnId.value = crypto.randomUUID();
    query.value = "";
    evidence.value = [];
    answerParts.value = [];
    limitations.value = [];
    total.value = 0;
    activeJob.value = null;
    activeQuestionId.value = "";
  }
  error.value = "";
  submitted.value = text;
  submittedMode.value = mode;
  try {
    if (!mockEnabled && mode === "qa") {
      const consent = await findActiveConsent("course_question", [courseId]);
      if (token !== generation) return;
      if (!consent) {
        consentHint.value = true;
        error.value = "请先授权当前课程使用资料问答。";
        busy.value = false;
        void keepLatestVisible();
        return;
      }
      const signature = `${courseId}:${consent.id}:${text}`;
      if (pendingQuestionKey?.signature !== signature) {
        pendingQuestionKey = { signature, key: crypto.randomUUID() };
      }
      const receipt = await createCourseQuestion(courseId, {
        question: text,
        consentId: consent.id,
        idempotencyKey: pendingQuestionKey.key,
      });
      if (token !== generation) return;
      activeQuestionId.value = receipt.resourceId ?? "";
      void pollCourseQuestionJob(
        receipt.jobId,
        receipt.resourceId ?? "",
        token,
      );
      return;
    }

    if (!mockEnabled) {
      const response = await searchCourseSources(
        courseId,
        text,
        append ? evidence.value.length : 0,
      );
      if (token !== generation) return;
      const seen = new Set(evidence.value.map((item) => item.key));
      evidence.value = [
        ...evidence.value,
        ...response.items
          .filter((item) => !seen.has(item.chunkId))
          .map((item) => ({
            key: item.chunkId,
            text: item.text,
            score: item.score,
            materialId: item.source.materialId,
            fileName: item.source.fileName,
            page: item.source.page,
            valid: item.source.valid,
          })),
      ];
      total.value = response.total;
      saveResult(currentTurn.value);
      busy.value = false;
      void keepLatestVisible();
      return;
    }

    const materials = await listMaterials(courseId);
    const all = await Promise.all(
      materials
        .filter((item) => item.status === "ready")
        .map(async (item) => ({
          item,
          pages: await listPages(item.id, item.pageCount),
        })),
    );
    if (token !== generation) return;
    const match = findEvidenceMatch(all, text.toLowerCase());
    if (match) {
      evidence.value = [
        {
          key: match.item.id + ":" + match.page.page,
          text: match.page.text ?? "",
          materialId: match.item.id,
          fileName: match.item.fileName,
          page: match.page.page,
          valid: true,
        },
      ];
      total.value = 1;
    }
    saveResult(currentTurn.value);
    busy.value = false;
    void keepLatestVisible();
  } catch (cause) {
    if (token === generation) {
      error.value = formatError(cause, "资料暂不可读取，可以重试。");
      consentHint.value =
        error.value.includes("授权") ||
        (cause instanceof ApiError && /CONSENT/.test(cause.code));
      busy.value = false;
      void keepLatestVisible();
    }
  }
}

const courseOptions = computed(() =>
  courses.value.map((course) => ({ value: course.id, label: course.name })),
);
function switchToSourceSearch() {
  tutorMode.value = "search";
  if (submitted.value) {
    query.value = submitted.value;
    void ask();
  }
}
</script>

<template>
  <section aria-labelledby="tutor-title">
    <header class="ep-page-head">
      <div>
        <h1 id="tutor-title">AI 答疑</h1>
      </div>
      <label v-if="courses.length" class="ep-course-select"
        >当前资料库
        <AppSelect
          :model-value="selected?.id ?? ''"
          :options="courseOptions"
          aria-label="当前资料库"
          @change="
            tutorRouter.replace({
              path: '/tutor',
              query: { course: String($event) },
            })
          "
        />
      </label>
    </header>
    <p v-if="courseError" class="ep-error" role="alert">
      {{ courseError }} <button type="button" @click="refresh">重试</button>
    </p>
    <p v-if="loading" class="ep-banner" role="status">正在加载课程…</p>
    <div
      class="tutor-layout"
      :class="{ 'tutor-start': starting, 'without-sources': !evidence.length }"
    >
      <article class="ep-card tutor-panel">
        <header class="ep-card-head tutor-header">
          <div class="ep-row">
            <span class="ep-metric-icon"
              ><ChatDotRound aria-hidden="true"
            /></span>
            <div>
              <h2>{{ selected?.name ?? "请选择课程" }}</h2>
              <small>{{
                mockEnabled
                  ? "示例资料检索"
                  : tutorMode === "qa"
                    ? "课程问答"
                    : "课程原文检索"
              }}</small>
            </div>
          </div>
          <div class="ep-actions">
            <button
              type="button"
              class="ep-btn-sm auto-history"
              role="switch"
              :aria-checked="autoSave"
              :disabled="!selected"
              @click="toggleAutoSave"
              title="开启后自动保存后续的检索结果和问答"
            >
              自动保存记录<span aria-hidden="true"></span>
            </button>
            <button
              type="button"
              class="ep-btn-sm"
              :disabled="busy || !selected"
              @click="showLibrary"
            >
              已保存 · {{ saved.length }}
            </button>
            <button
              v-if="history.length || submitted"
              type="button"
              class="ep-btn-sm tone-danger"
              :disabled="busy"
              @click="clearConversation"
            >
              清空会话
            </button>
            <div
              v-if="!mockEnabled"
              class="ep-tabs tutor-mode-tabs"
              role="group"
              aria-label="问答方式"
            >
              <button
                type="button"
                :aria-pressed="tutorMode === 'search'"
                @click="tutorMode = 'search'"
              >
                原文检索
              </button>
              <button
                type="button"
                :aria-pressed="tutorMode === 'qa'"
                @click="tutorMode = 'qa'"
              >
                课程问答
              </button>
            </div>
            <span v-else class="ep-badge">来源可查</span>
          </div>
        </header>
        <p v-if="warning" role="alert" class="ep-error">{{ warning }}</p>
        <dialog
          ref="library"
          class="ep-dialog turn-library"
          aria-label="本机已保存记录"
        >
          <header class="ep-card-head">
            <h3>{{ selected?.name }} · 本机已保存</h3>
            <button type="button" class="ep-btn-sm" @click="library?.close()">
              关闭
            </button>
          </header>
          <div class="ep-tabs">
            <button
              type="button"
              :aria-pressed="libraryMode === 'search'"
              @click="libraryMode = 'search'"
            >
              原文检索
            </button>
            <button
              v-if="!mockEnabled"
              type="button"
              :aria-pressed="libraryMode === 'qa'"
              @click="libraryMode = 'qa'"
            >
              课程问答
            </button>
          </div>
          <p class="ep-muted">
            只在此浏览器保存当前结果。清空会话会保留已保存的记录。
          </p>
          <p v-if="warning" role="alert" class="ep-error">{{ warning }}</p>
          <p v-else-if="!stored.length" class="ep-empty">
            暂无已保存的{{ libraryMode === "qa" ? "问答" : "检索" }}记录。
          </p>
          <ul class="ep-list">
            <li v-for="item in stored" :key="item.id" class="turn-item">
              <button type="button" class="turn-link" @click="viewTurn(item)">
                {{ item.question
                }}<small>{{
                  new Date(item.savedAt).toLocaleString("zh-CN")
                }}</small>
              </button>
              <button
                type="button"
                class="ep-btn-sm tone-danger"
                @click="removeTurn(item.id)"
              >
                删除
              </button>
            </li>
          </ul>
        </dialog>
        <div
          ref="messages"
          class="tutor-messages"
          role="log"
          aria-label="资料检索记录"
          tabindex="0"
        >
          <div v-if="starting" class="tutor-welcome">
            <h2>
              {{ tutorMode === "qa" ? "想弄懂哪个问题？" : "在讲义中查找原文" }}
            </h2>
            <p>
              {{
                tutorMode === "qa"
                  ? "围绕当前课程提问，结合回答中的引用回到原文核对。"
                  : "输入关键词或一句话，查看相关段落和所在页码。"
              }}
            </p>
          </div>
          <div v-if="!selected && !loading" class="tutor-message">
            <span class="ep-metric-icon"
              ><ChatDotRound aria-hidden="true"
            /></span>
            <p class="tutor-bubble">
              请先选择课程。
              <RouterLink class="ep-button ep-btn-sm tone-indigo" to="/courses"
                >前往课程</RouterLink
              >
            </p>
          </div>
          <template v-for="turn in history" :key="turn.id">
            <div class="tutor-user">
              <p>{{ turn.question }}</p>
              <span class="ep-metric-icon"><User aria-hidden="true" /></span>
            </div>
            <div class="tutor-message">
              <span class="ep-metric-icon"
                ><ChatDotRound aria-hidden="true"
              /></span>
              <div class="tutor-bubble">
                <template v-if="turn.mode === 'qa' && turn.answerParts.length">
                  <div
                    v-for="(part, partIndex) in turn.answerParts"
                    :key="partIndex"
                    class="tutor-excerpt"
                    :class="{
                      'is-course-evidence': part.type === 'course_evidence',
                      'is-general-explanation':
                        part.type === 'general_explanation',
                    }"
                  >
                    <span
                      class="ep-badge"
                      :data-state="
                        part.type === 'course_evidence' ? 'ready' : undefined
                      "
                      >{{
                        part.type === "course_evidence"
                          ? "课程资料依据"
                          : "通用补充说明"
                      }}</span
                    >
                    <p>
                      <TextHighlight
                        :text="part.text"
                        :phrases="part.highlights"
                      />
                    </p>
                    <div
                      v-if="part.sources.length"
                      class="ep-actions tutor-part-sources"
                    >
                      <template v-for="src in part.sources" :key="src.key">
                        <RouterLink
                          v-if="src.valid"
                          class="ep-button ep-btn-sm tone-teal"
                          :to="{
                            path: '/learning',
                            query: {
                              course: selected?.id,
                              material: src.materialId,
                              page: src.page,
                              chunk: src.key,
                            },
                          }"
                          ><Document class="ep-icon" aria-hidden="true" />{{
                            src.fileName
                          }}
                          · P.{{ src.page }}</RouterLink
                        >
                        <span v-else class="ep-badge">来源已失效</span>
                      </template>
                    </div>
                  </div>
                  <ul v-if="turn.limitations.length" class="tutor-limitations">
                    <li v-for="lim in turn.limitations" :key="lim">
                      {{ lim }}
                    </li>
                  </ul>
                </template>
                <template v-else>
                  <p v-if="!turn.evidence.length">当前资料库未找到相关原文。</p>
                  <div
                    v-for="item in turn.evidence"
                    :key="item.key"
                    class="tutor-excerpt"
                  >
                    <p>
                      <TextHighlight :text="item.text" :query="turn.question" />
                    </p>
                    <small v-if="item.score !== undefined" class="ep-muted"
                      >相关度 {{ item.score.toFixed(3) }}</small
                    >

                    <RouterLink
                      v-if="item.valid"
                      class="ep-button ep-btn-sm tone-teal"
                      :to="{
                        path: '/learning',
                        query: {
                          course: selected?.id,
                          material: item.materialId,
                          page: item.page,
                          ...(mockEnabled ? {} : { chunk: item.key }),
                        },
                      }"
                      ><Document class="ep-icon" aria-hidden="true" />{{
                        item.fileName
                      }}
                      · P.{{ item.page }}</RouterLink
                    ><span v-else class="ep-badge">来源已失效</span>
                  </div>
                </template>
                <div class="turn-tools">
                  <button
                    type="button"
                    class="ep-btn-sm"
                    :disabled="savedLabel(turn) === '已保存'"
                    title="保存到当前浏览器"
                    @click="change(turn.id, turn)"
                  >
                    {{ savedLabel(turn) }}
                  </button>
                  <button
                    type="button"
                    class="ep-btn-sm tone-danger"
                    @click="removeTurn(turn.id)"
                  >
                    删除
                  </button>
                </div>
              </div>
            </div>
          </template>
          <template v-if="submitted">
            <div class="tutor-user current-question">
              <p>{{ submitted }}</p>
              <span class="ep-metric-icon"><User aria-hidden="true" /></span>
            </div>
            <div class="tutor-message">
              <span class="ep-metric-icon"
                ><ChatDotRound aria-hidden="true"
              /></span>
              <div class="tutor-bubble">
                <div v-if="busy" class="tutor-status" role="status">
                  <p>
                    {{
                      submittedMode === "qa"
                        ? (jobStageLabels[activeJob?.stage ?? ""] ??
                          "正在处理课程问答…")
                        : "正在查找资料…"
                    }}
                  </p>
                  <button
                    v-if="
                      submittedMode === 'qa' &&
                      activeJob &&
                      (activeJob.status === 'pending' ||
                        activeJob.status === 'running')
                    "
                    type="button"
                    @click="handleCancelQaJob"
                  >
                    取消任务
                  </button>
                </div>
                <div v-if="error" class="ep-error" role="alert">
                  <span>{{ error }}</span>
                  <div class="ep-actions">
                    <ConsentAction
                      v-if="consentHint"
                      :action="!query.trim() ? '发送问题' : undefined"
                      :request-key="submitted"
                      @proceed="
                        query = submitted;
                        sendGranted();
                      "
                      class="primary"
                      purpose="course_question"
                      :courses="selected ? [selected] : []"
                      @granted="consentGranted"
                      >模型授权</ConsentAction
                    >
                    <button
                      v-if="submittedMode === 'qa' && activeJob?.canRetry"
                      type="button"
                      @click="handleRetryQaJob"
                    >
                      重试任务
                    </button>
                    <button
                      v-else-if="!consentHint"
                      type="button"
                      @click="
                        query = submitted;
                        ask();
                      "
                    >
                      重试
                    </button>
                    <button
                      v-if="submittedMode === 'qa' && !mockEnabled"
                      type="button"
                      @click="switchToSourceSearch"
                    >
                      改用原文检索
                    </button>
                  </div>
                </div>
                <template v-if="submittedMode === 'qa'">
                  <div
                    v-for="(part, partIndex) in answerParts"
                    :key="partIndex"
                    class="tutor-excerpt"
                    :class="{
                      'is-course-evidence': part.type === 'course_evidence',
                      'is-general-explanation':
                        part.type === 'general_explanation',
                    }"
                  >
                    <span
                      class="ep-badge"
                      :data-state="
                        part.type === 'course_evidence' ? 'ready' : undefined
                      "
                      >{{
                        part.type === "course_evidence"
                          ? "课程资料依据"
                          : "通用补充说明"
                      }}</span
                    >
                    <p>
                      <TextHighlight
                        :text="part.text"
                        :phrases="part.highlights"
                      />
                    </p>
                    <div
                      v-if="part.sources.length"
                      class="ep-actions tutor-part-sources"
                    >
                      <template v-for="src in part.sources" :key="src.key">
                        <RouterLink
                          v-if="src.valid"
                          class="ep-button ep-btn-sm tone-teal"
                          :to="{
                            path: '/learning',
                            query: {
                              course: selected?.id,
                              material: src.materialId,
                              page: src.page,
                              chunk: src.key,
                            },
                          }"
                          ><Document class="ep-icon" aria-hidden="true" />{{
                            src.fileName
                          }}
                          · P.{{ src.page }}</RouterLink
                        >
                        <span v-else class="ep-badge">来源已失效</span>
                      </template>
                    </div>
                  </div>
                  <ul v-if="limitations.length" class="tutor-limitations">
                    <li v-for="lim in limitations" :key="lim">{{ lim }}</li>
                  </ul>
                </template>
                <template v-else>
                  <p v-if="!busy && !error && !evidence.length">
                    未找到相关原文
                  </p>
                  <div
                    v-for="item in evidence"
                    :key="item.key"
                    class="tutor-excerpt"
                  >
                    <p>
                      <TextHighlight :text="item.text" :query="submitted" />
                    </p>
                    <small v-if="item.score !== undefined" class="ep-muted"
                      >相关度 {{ item.score.toFixed(3) }}</small
                    >

                    <RouterLink
                      v-if="item.valid"
                      class="ep-button ep-btn-sm tone-teal"
                      :to="{
                        path: '/learning',
                        query: {
                          course: selected?.id,
                          material: item.materialId,
                          page: item.page,
                          ...(mockEnabled ? {} : { chunk: item.key }),
                        },
                      }"
                      ><Document class="ep-icon" aria-hidden="true" />{{
                        item.fileName
                      }}
                      · P.{{ item.page }}</RouterLink
                    ><span v-else class="ep-badge">来源已失效</span>
                  </div>
                  <button
                    v-if="!mockEnabled && evidence.length < total"
                    type="button"
                    :disabled="busy"
                    @click="ask(true)"
                  >
                    查看更多结果
                  </button>
                </template>
                <div class="turn-tools" v-if="!busy">
                  <button
                    type="button"
                    class="ep-btn-sm"
                    v-if="!error"
                    :disabled="savedLabel(currentTurn) === '已保存'"
                    title="保存到当前浏览器"
                    @click="change(currentTurn.id, currentTurn)"
                  >
                    {{ savedLabel(currentTurn) }}
                  </button>
                  <button
                    type="button"
                    class="ep-btn-sm tone-danger"
                    @click="removeTurn(currentTurn.id)"
                  >
                    删除
                  </button>
                </div>
              </div>
            </div>
          </template>
        </div>
        <div class="tutor-compose">
          <div
            v-if="
              !mockEnabled && tutorMode === 'qa' && qaConsentReady === false
            "
            class="ep-banner ep-card-head tutor-consent-bar"
            role="status"
          >
            <span>当前课程尚未开通「课程资料问答」授权</span>
            <ConsentAction
              ref="qaConsent"
              :action="query.trim() ? '发送问题' : undefined"
              :request-key="query"
              @proceed="sendGranted"
              class="primary"
              purpose="course_question"
              :courses="selected ? [selected] : []"
              @granted="consentGranted"
              >授权课程问答</ConsentAction
            >
          </div>
          <div v-if="suggestions.length" class="ep-actions tutor-suggestions">
            <button
              v-for="term in suggestions"
              :key="term"
              type="button"
              :disabled="busy"
              @click="
                query = term;
                ask();
              "
            >
              {{ term }}
            </button>
          </div>
          <form class="ep-actions tutor-form" @submit.prevent="ask()">
            <input
              v-model="query"
              class="ep-control"
              aria-label="问题或检索词"
              maxlength="1000"
              :disabled="!selected"
              :placeholder="promptExample"
            />
            <button
              type="submit"
              class="primary"
              :disabled="busy || !selected || !query.trim()"
            >
              <Position class="ep-icon" aria-hidden="true" />{{
                !mockEnabled && tutorMode === "qa" ? "发起问答" : "查找依据"
              }}
            </button>
          </form>
        </div>
      </article>
      <div v-if="evidence.length" class="tutor-sidebar">
        <aside class="ep-card">
          <h2>{{ submittedMode === "search" ? "检索来源" : "当前引用" }}</h2>
          <p
            v-if="evidence.some((item) => item.score !== undefined)"
            class="ep-muted"
          >
            相关度越高，原文与检索词越匹配。
          </p>
          <ul class="ep-list tutor-sources">
            <li v-for="item in evidence" :key="item.key" class="tutor-source">
              <span class="tutor-pdf-badge" aria-hidden="true">PDF</span>
              <RouterLink
                v-if="item.valid"
                :to="{
                  path: '/learning',
                  query: {
                    course: selected?.id,
                    material: item.materialId,
                    page: item.page,
                    ...(mockEnabled ? {} : { chunk: item.key }),
                  },
                }"
                ><strong>{{ item.fileName }}</strong
                ><small>第 {{ item.page }} 页</small></RouterLink
              >
              <span v-else>{{ item.fileName }} · 来源已失效</span
              ><CircleCheck
                v-if="item.valid"
                class="ep-icon source-valid"
                aria-label="来源有效"
              />
            </li>
          </ul>
        </aside>
        <aside class="ep-card">
          <div class="ep-actions">
            <RouterLink class="ep-button tone-teal" to="/materials"
              >课程资料</RouterLink
            >
            <RouterLink
              v-if="!mockEnabled"
              class="ep-button tone-amber"
              to="/consents"
              >模型授权</RouterLink
            >
          </div>
        </aside>
      </div>
    </div>
  </section>
</template>

<style scoped>
.auto-history {
  gap: 8px;
}
.auto-history span {
  background: var(--input-line);
  width: 27px;
  height: 16px;
  border-radius: 9px;
  padding: 3px;
  box-sizing: border-box;
}
.auto-history span::before {
  content: "";
  display: block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: white;
  transition: transform 140ms ease;
}
.auto-history[aria-checked="true"] span {
  background: var(--accent-fill);
}
.auto-history[aria-checked="true"] span::before {
  transform: translateX(11px);
}
.tutor-header {
  flex-wrap: wrap;
  gap: 10px;
}
.turn-tools {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 10px;
}
.turn-library {
  width: min(560px, 90vw);
  max-height: 75vh;
  padding: 22px;
  overflow: auto;
}
.turn-library .ep-tabs {
  margin-top: 14px;
}
.turn-library p {
  font-size: var(--text-ui);
}
.turn-item {
  display: flex;
  align-items: center;
  gap: 12px;
  border-top: 1px solid var(--line-soft);
  padding: 8px 0;
}
.turn-link {
  flex: 1;
  display: grid;
  gap: 4px;
  text-align: left;
  justify-content: start;
  white-space: normal;
  overflow-wrap: anywhere;
  min-width: 0;
  height: auto;
  background: transparent;
  border: none;
  box-shadow: none;
}
.turn-link small {
  color: var(--muted);
  font-weight: 400;
}

.tutor-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: var(--space-4);
  align-items: start;
}
.tutor-layout .ep-card {
  margin: 0;
}
.tutor-sidebar {
  display: grid;
  gap: var(--space-4);
}
.tutor-panel {
  padding: 0;
  overflow: hidden;
  min-height: 600px;
  display: flex;
  flex-direction: column;
}
.tutor-header {
  min-height: 66px;
  padding: 12px 18px;
}
.tutor-mode-tabs {
  flex: none;
}
.tutor-consent-bar {
  margin-bottom: 10px;
  padding: 8px 12px;
  font-size: var(--text-ui);
}
.tutor-header small,
.tutor-source small {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  font-size: var(--text-caption);
}
.tutor-layout.without-sources {
  grid-template-columns: minmax(0, 1fr);
}
.tutor-start .tutor-panel {
  min-height: clamp(360px, 53vh, 530px);
}
.tutor-start .tutor-messages {
  border-block: none;
  min-height: 0;
  background: var(--surface);
  display: grid;
  align-items: end;
  justify-content: center;
  padding: 32px 18px 12px;
  text-align: center;
}
.tutor-welcome h2 {
  font-size: clamp(21px, 1.8vw, 26px);
  letter-spacing: -0.02em;
}
.tutor-welcome p {
  color: var(--muted);
  line-height: 1.7;
  margin: 10px 0;
}
.tutor-start .tutor-compose {
  width: min(100%, 720px);
  margin: 0 auto auto;
  padding-bottom: clamp(56px, 12vh, 136px);
}
.tutor-start .tutor-form {
  padding: 10px;
  border-color: var(--line);
  box-shadow: var(--shadow);
}
.tutor-messages {
  flex: 1;
  min-height: 360px;
  max-height: 560px;
  overflow: auto;
  scrollbar-width: thin;
  border-block: 1px solid var(--line-soft);
  padding: var(--space-6);
  background: var(--surface-alt);
}
.tutor-message,
.tutor-user {
  display: flex;
  align-items: start;
  gap: 9px;
  margin-bottom: 16px;
}
.tutor-user {
  justify-content: end;
}
.tutor-user p,
.tutor-bubble {
  max-width: min(82%, 720px);
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 3px 11px 11px 11px;
  background: var(--surface-elevated);
  overflow-wrap: anywhere;
}
.tutor-user p {
  color: #ffffff;
  border-color: transparent;
  background: var(--accent-fill);
  border-radius: 11px 3px 11px 11px;
}
.tutor-bubble > p,
.tutor-excerpt p {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.75;
}
.tutor-excerpt .ep-badge {
  margin-bottom: 6px;
}
.tutor-excerpt.is-course-evidence {
  padding: 10px 12px;
  border: 1px solid var(--teal-line);
  border-inline-start: 3px solid var(--teal);
  border-radius: var(--radius-control);
  background: color-mix(in srgb, var(--teal) 5%, var(--surface));
}
.tutor-excerpt.is-general-explanation {
  padding: 10px 12px;
  border: 1px dashed var(--line);
  border-inline-start: 3px solid var(--indigo);
  border-radius: var(--radius-control);
  background: var(--surface-alt);
}
.tutor-excerpt + .tutor-excerpt {
  margin-top: 10px;
  border-top: 1px solid var(--line-soft);
  padding-top: 10px;
}
.tutor-part-sources {
  margin-top: 6px;
}
.tutor-excerpt .ep-button {
  margin-top: 6px;
  white-space: normal;
  text-align: left;
  font-size: var(--text-caption);
}
.tutor-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.tutor-status p {
  margin: 0;
  color: var(--muted);
}
.tutor-limitations {
  margin: 10px 0 0;
  padding: 8px 10px 8px 24px;
  border-radius: var(--radius-control);
  background: var(--warning-soft);
  color: var(--warning);
  font-size: var(--text-caption);
}
.tutor-sources {
  gap: 0;
  margin-top: 12px;
  border-top: 1px solid var(--line-soft);
}
.tutor-source {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto;
  gap: 9px;
  align-items: center;
  min-height: 58px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line-soft);
}
.tutor-source:last-child {
  border-bottom: 0;
}
.tutor-pdf-badge {
  width: 34px;
  height: 34px;
  border-radius: var(--radius-control);
  display: grid;
  place-items: center;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 9px;
  font-weight: 800;
}
.tutor-source a {
  text-decoration: none;
  min-width: 0;
}
.tutor-source strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-caption);
}
.source-valid {
  color: var(--positive);
}
.tutor-guardrails {
  gap: var(--space-2);
  margin-top: 12px;
}
.tutor-guardrails li {
  padding: 10px 12px;
  border-radius: var(--radius-control);
  border: 1px solid var(--line-soft);
  background: var(--surface-alt);
  color: var(--muted);
  font-size: var(--text-caption);
}
.tutor-materials-link {
  margin-top: 12px;
}
.tutor-compose {
  padding: 12px 18px 16px;
  background: var(--surface);
}
.tutor-suggestions {
  margin-bottom: 10px;
}
.tutor-suggestions button {
  min-height: 28px;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: var(--text-caption);
  color: var(--muted);
}
.tutor-form {
  transition:
    border-color var(--ease),
    box-shadow var(--ease);
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface-elevated);
  flex-wrap: nowrap;
}
.tutor-form input {
  flex: 1;
  border: 0;
  background: transparent;
  min-height: 34px;
  padding-inline: 8px;
}
.tutor-form input:focus-visible {
  outline: 0;
}
.tutor-form:focus-within {
  border-color: var(--soft-line);
  box-shadow: var(--focus);
}
@media (max-width: 890px) {
  .tutor-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
