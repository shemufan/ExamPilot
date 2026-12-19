<script setup lang="ts">
import { isLearningQuiz, rememberPaper } from "./memory";

import {
  Aim,
  CircleCheck,
  Document,
  Lock,
  Timer,
} from "@element-plus/icons-vue";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { weakThreshold } from "./review";
import { findDraft, saveDraft, restoreAnswers } from "./answerDrafts";
import AppSelect from "../../components/AppSelect.vue";
import QuestionMap from "../../components/QuestionMap.vue";
import { apiClient, mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { useCourses } from "../../workspace/courses";
import {
  describeJob,
  formatPlanImpactReasons,
  formatUserError,
} from "../../workspace/jobPresentation";
import KnowledgeText from "../materials/KnowledgeText.vue";
import WrongBook from "./WrongBook.vue";
import ConsentAction from "../consents/ConsentAction.vue";
import { activeMode } from "../../workspace/preferences";
import { recordStudyActivity } from "../../workspace/readingPosition";
import { browserState } from "../../workspace/storage";
import { showToast } from "../../workspace/toast";
import type { components } from "../../types/api.generated";
import { notifyJobSubmitted, getJob, listKnowledge } from "../materials/data";
import {
  confirmDeleteSubmission,
  previewDeleteSubmission,
  retakeAssessment,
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
const { courses, selected, refresh, error: courseError } = useCourses();
const router = useRouter();
const route = useRoute();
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
const wrongOnly = ref(false);
const historySource = ref("all");
const remoteResult = ref<Schema["AssessmentResult"] | null>(null);
const resultPaper = ref<Schema["Assessment"] | null>(null);
const resultQuestionsById = computed<
  Record<string, Schema["Assessment"]["questions"][number]>
>(() =>
  Object.fromEntries(
    (resultPaper.value?.questions ?? []).map((question) => [
      question.id,
      question,
    ]),
  ),
);
const remoteMastery = ref<Schema["Mastery"][]>([]);
const knowledgeTitles = ref<Record<string, string>>({});
const eligiblePointCount = ref<number | null>(null);
const selfScores = ref<Record<string, string>>({});
const feedbackReasons = ref<Record<string, string>>({});
const generateKind = ref<Schema["AssessmentKind"]>("diagnostic");
const generateCount = ref(5);
const customCount = ref(false);
const eligibleIds = ref<string[]>([]),
  targets = ref<string[]>([]);
const previousScores = ref<Record<string, number | null>>({});
function prepareRetest(ids: string[]) {
  targets.value = [...ids];
  generateKind.value = "retest";
  remoteResult.value = null;
  generateCount.value = Math.max(1, ids.length);
  customCount.value = true;
  void nextTick(() =>
    document
      .querySelector(".assessment-entry")
      ?.scrollIntoView({ block: "center" }),
  );
}
watch(generateKind, (kind) => {
  if (kind !== "retest") targets.value = [];
});
watch(
  () => route.query.minutes,
  (n) => {
    if (["3", "5", "10", "15"].includes(String(n))) {
      generateCount.value = Math.max(1, Math.floor(Number(n) / 2));
      customCount.value = true;
    }
  },
  { immediate: true },
);

const assessmentConsent = ref<InstanceType<typeof ConsentAction>>();
watch(
  activeMode,
  (mode) => {
    if (!customCount.value) generateCount.value = mode === "fragment" ? 2 : 5;
  },
  { immediate: true },
);
const pendingJobId = ref("");
const pendingJobStatus = ref("");
const remoteBusy = ref(false);
const remoteNotice = ref("");
const remoteError = ref("");
const assessmentConsentRecovery = ref(false);
const loading = ref(false);
const reload = ref(0);
const masteryError = ref("");
const masterySearch = ref("");
const knowledgeError = ref("");
const pointCount = ref(0);
const conflicts = ref<Record<string, boolean>>({});
function mergeMastery(items: Schema["Mastery"][]) {
  const old = new Map(
    remoteMastery.value.map((item) => [item.knowledgePointId, item]),
  );
  remoteMastery.value = items.map((item) => {
    const id = item.knowledgePointId;
    const previous = old.get(id);
    if (previous && previous.revision > item.revision) return previous;
    if (
      previous &&
      isSelfDirty(previous) &&
      parseSelfScore(id) !== item.selfAssessment
    ) {
      if (previous.revision !== item.revision) conflicts.value[id] = true;
    } else {
      selfScores.value[id] = String(item.selfAssessment ?? "");
      delete conflicts.value[id];
    }
    return item;
  });
}
function resolveScore(item: Schema["Mastery"], useSaved: boolean) {
  if (useSaved)
    selfScores.value[item.knowledgePointId] = String(item.selfAssessment ?? "");
  delete conflicts.value[item.knowledgePointId];
  if (remoteError.value.startsWith("已保存 ")) remoteError.value = "";
}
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
  return formatUserError(cause, fallback);
}

onMounted(refresh);
watch(
  remoteAnswers,
  (answers) => {
    const paper = remoteAssessment.value;
    if (paper) saveDraft(paper.courseId, paper.id, answers);
  },
  { deep: true, flush: "sync" },
);
function confirmLeave() {
  if (mockEnabled) return true;
  const notices = [];
  if (remoteAssessment.value && Object.keys(remoteAnswers.value).length)
    notices.push("答卷尚未提交，可在本标签页的测评历史中继续作答。");
  if (dirtyMastery.value.length) notices.push("未保存的自评修改会丢失。");
  return (
    !notices.length || window.confirm(notices.join("\n") + "\n确定离开吗？")
  );
}
onBeforeRouteLeave((to) => to.path === "/auth" || confirmLeave());
onBeforeRouteUpdate(
  (to, from) =>
    (to.query.course === from.query.course &&
      to.query.assessment === from.query.assessment) ||
    confirmLeave(),
);
function changeCourse(course: string) {
  if (course === selected.value?.id) return;
  void router.replace({ path: "/assessment", query: { course } });
}
let requestSequence = 0;
watch(
  () => (mockEnabled ? attemptKey.value : selected.value?.id),
  (key) => {
    requestSequence++;
    const saved = key && mockEnabled ? attempts.value[key] : undefined;
    status.value = saved?.status ?? "intro";
    answers.value = { ...saved?.answers };
    pendingJobId.value = "";
    assessmentConsentRecovery.value = false;
    remoteNotice.value = "";
    remoteResult.value = null;
    resultPaper.value = null;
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
  async ([id], previous, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    if (mockEnabled || !id) return;
    if (previous?.[0] !== id) {
      remoteList.value = [];
      remoteMastery.value = [];
      selfScores.value = {};
      conflicts.value = {};
      knowledgeTitles.value = {};
      eligibleIds.value = [];
      targets.value = [];
      previousScores.value = {};
      masteryError.value = "";
      masterySearch.value = "";
      knowledgeError.value = "";
      eligiblePointCount.value = null;
    }
    loading.value = true;
    remoteError.value = "";
    const [assessments, mastery, knowledge] = await Promise.allSettled([
      apiClient.get<Schema["AssessmentList"]>(
        "/courses/" + encodeURIComponent(id) + "/assessments",
      ),
      listMastery(id),
      listKnowledge(id),
    ]);
    if (!active) return;
    if (assessments.status === "fulfilled") {
      remoteList.value = assessments.value.items;
      for (const item of assessments.value.items)
        if (item.status !== "ready" && findDraft(id, item.id))
          saveDraft(id, item.id, {});
    } else
      remoteError.value = formatError(assessments.reason, "测评记录读取失败。");
    masteryError.value =
      mastery.status === "rejected" ? "掌握记录读取失败。" : "";
    if (mastery.status === "fulfilled") mergeMastery(mastery.value);
    knowledgeError.value =
      knowledge.status === "rejected" ? "知识点范围读取失败。" : "";
    if (knowledge.status === "fulfilled") {
      const points = knowledge.value;
      knowledgeTitles.value = Object.fromEntries(
        points.map((point) => [point.id, point.title]),
      );
      pointCount.value = points.length;
      eligibleIds.value = points
        .filter((p) => p.included && p.eligibleForAssessment)
        .map((p) => p.id);
      eligiblePointCount.value = points.filter(
        (point) => point.included && point.eligibleForAssessment,
      ).length;
    }
    loading.value = false;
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
      pendingJobStatus.value = describeJob(job);
      if (job.status === "pending" || job.status === "running") {
        timer = setTimeout(tick, 2000);
        return;
      }
      pendingJobId.value = "";
      if (job.status === "succeeded" && job.result?.type === "assessment") {
        reload.value++;
        if (
          dirtyMastery.value.length ||
          remoteBusy.value ||
          remoteAssessment.value ||
          remoteResult.value
        ) {
          remoteNotice.value = "新测评已生成，可在测评历史中开始作答。";
        } else {
          remoteNotice.value = "新测评已生成，可直接开始作答。";
          await openAssessment(job.result.assessmentId);
        }
      } else if (job.status === "failed" || job.status === "cancelled") {
        remoteNotice.value = "";
        remoteError.value = `测评生成${job.status === "failed" ? "失败" : "已取消"}：${job.error.message}`;
      }
    } catch (cause) {
      if (!active) return;
      if (cause instanceof ApiError && !cause.retryable) {
        pendingJobId.value = "";
        remoteNotice.value = "";
        remoteError.value = formatError(cause, "无法获取生成进度。");
      } else {
        pendingJobStatus.value = "进度暂不可用，正在重新连接…";
        timer = setTimeout(tick, 5000);
      }
    }
  }
  void tick();
});

watch(
  [() => route.query.assessment, () => selected.value?.id],
  ([id, course]) => {
    if (
      !mockEnabled &&
      typeof id === "string" &&
      course &&
      (!route.query.course || route.query.course === course)
    )
      void openAssessment(id);
  },
  { immediate: true, flush: "post" },
);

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
    if (
      selected.value?.id === res.courseId &&
      (decision === "deferred" || decision === "skipped")
    ) {
      void router.push({
        path: "/learning",
        query: { course: selected.value?.id },
      });
    }
  } catch (cause) {
    remoteError.value = formatError(cause, "保存诊断选择失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function handleGenerateAssessment() {
  if (
    !selected.value ||
    remoteBusy.value ||
    pendingJobId.value ||
    loading.value ||
    knowledgeError.value ||
    !eligiblePointCount.value
  )
    return;
  const courseId = selected.value.id;
  remoteBusy.value = true;
  remoteError.value = "";
  assessmentConsentRecovery.value = false;
  remoteNotice.value = "";
  try {
    if (
      targets.value.some((id) => !eligibleIds.value.includes(id)) ||
      targets.value.length > generateCount.value
    )
      throw new Error("请核对复测范围，题量不能少于选定知识点数。");
    const receipt = await generateAssessment(
      selected.value.id,
      generateKind.value,
      Number(generateCount.value),
      crypto.randomUUID(),
      targets.value,
    );
    if (courseId !== selected.value?.id) return;
    targets.value = [];
    notifyJobSubmitted();
    pendingJobId.value = receipt.jobId;
    remoteNotice.value = "已提交出题任务，正在后台生成…";
  } catch (cause) {
    if (courseId !== selected.value?.id) return;
    remoteError.value = formatError(cause, "提交出题任务失败。");
    assessmentConsentRecovery.value =
      (cause instanceof ApiError && /CONSENT/.test(cause.code)) ||
      remoteError.value.includes("授权");
    if (assessmentConsentRecovery.value) {
      remoteError.value = "";
      void nextTick(() => assessmentConsent.value?.open());
    }
  } finally {
    remoteBusy.value = false;
  }
}

function assessmentConsentGranted() {
  assessmentConsentRecovery.value = false;
  remoteError.value = "";
  remoteNotice.value = "已授权，可以生成测评了。";
}

async function openAssessment(id: string) {
  const courseId = selected.value?.id;
  const seq = ++requestSequence;
  remoteError.value = "";
  remoteNotice.value = "";
  remoteResult.value = null;
  resultPaper.value = null;
  try {
    const data = await getAssessment(id);
    if (
      seq !== requestSequence ||
      courseId !== selected.value?.id ||
      data.courseId !== courseId
    )
      return;
    if (data.status !== "ready") {
      saveDraft(data.courseId, id, {});
      remoteNotice.value = "这份测评已结束，请查看最新记录。";
      reload.value++;
      return;
    }
    remoteAssessment.value = data;
    remoteAnswers.value = restoreAnswers(data);
    if (Object.keys(remoteAnswers.value).length)
      remoteNotice.value = "已恢复上次作答，交卷前可修改答案。";
  } catch (cause) {
    if (seq === requestSequence && courseId === selected.value?.id)
      remoteError.value = formatError(cause, "无法加载试卷内容。");
  }
}

async function handleSubmitRemote() {
  if (!remoteAssessment.value || !allRemoteAnswered.value || remoteBusy.value)
    return;
  const paper = remoteAssessment.value;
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
    saveDraft(paper.courseId, paper.id, {});
    if (remoteAssessment.value?.id !== paper.id) return;
    if (isLearningQuiz(paper.id))
      rememberPaper(
        paper.id,
        res.questionResults
          .filter((q) => q.validity === "valid")
          .map((q) => q.knowledgePointId),
        res.submittedAt,
      );
    wrongOnly.value = false;
    resultPaper.value = paper;
    remoteAssessment.value = null;
    previousScores.value = Object.fromEntries(
      remoteMastery.value.map((m) => [m.knowledgePointId, m.measuredScore]),
    );
    remoteResult.value = res;
    recordStudyActivity({
      type: "assessment_done",
      courseId: paper.courseId,
      assessmentId: paper.id,
      wrongCount: res.questionResults.filter((q) => q.isCorrect === false)
        .length,
      score: res.score,
      at: Date.now(),
    });
    remoteNotice.value = "答卷已提交并更新测量指标，当前正式计划保持不变。";
    showToast("答卷已提交并更新测量指标");
    reload.value++;
  } catch (cause) {
    remoteError.value = formatError(cause, "交卷失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function openResult(id: string) {
  wrongOnly.value = false;
  const courseId = selected.value?.id;
  const seq = ++requestSequence;
  remoteError.value = "";
  remoteResult.value = null;
  resultPaper.value = null;
  remoteAssessment.value = null;
  try {
    previousScores.value = {};
    const [data, paper] = await Promise.all([
      getAssessmentResult(id),
      getAssessment(id).catch(() => null),
    ]);
    if (seq === requestSequence && courseId === selected.value?.id) {
      remoteResult.value = data;
      resultPaper.value = paper;
    }
  } catch (cause) {
    if (seq === requestSequence && courseId === selected.value?.id)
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
    showToast("已提交题目反馈并重算得分");
  } catch (cause) {
    remoteError.value = formatError(cause, "反馈提交失败。");
  } finally {
    remoteBusy.value = false;
  }
}

async function handleRetake() {
  const previous = remoteResult.value;
  if (!previous || remoteBusy.value) return;
  const seq = ++requestSequence;
  remoteBusy.value = true;
  remoteError.value = "";
  try {
    const paper = await retakeAssessment(
      previous.assessmentId,
      crypto.randomUUID(),
    );
    if (
      requestSequence !== seq ||
      previous !== remoteResult.value ||
      selected.value?.id !== paper.courseId
    )
      return;
    reload.value++;
    await openAssessment(paper.id);
    if (remoteAssessment.value?.id === paper.id) {
      if (!Object.keys(remoteAnswers.value).length)
        remoteNotice.value = "已保留上次成绩，本次仅重答有效题目，单独计分。";
      document
        .getElementById("main-content")
        ?.scrollIntoView({ block: "start" });
    }
  } catch (cause) {
    if (requestSequence === seq)
      remoteError.value = formatError(cause, "暂时无法重新答题。");
  } finally {
    remoteBusy.value = false;
  }
}

const deleteDialog = ref<HTMLDialogElement>();
const deleteChoice = ref("");
const deletePreview = ref<Schema["DeletePreview"]>();
const deleteError = ref("");
const deleteLoading = ref(false);
const deletingSubmission = ref(false);
const submittedPapers = computed(() =>
  remoteList.value.filter(
    (paper) => paper.status === "submitted" && paper.submissionId,
  ),
);
const selectedSubmission = computed(() =>
  submittedPapers.value.find((paper) => paper.id === deleteChoice.value),
);
let deleteRequest = 0;
let deleteKey = "";

function resetDeletion() {
  deleteRequest++;
  deleteChoice.value = "";
  deletePreview.value = undefined;
  deleteError.value = "";
  deleteLoading.value = false;
  deleteKey = "";
}

function openDeleteDialog() {
  resetDeletion();
  deleteDialog.value?.showModal();
}

async function loadDeletionPreview(id: string) {
  deleteChoice.value = id;
  deletePreview.value = undefined;
  deleteError.value = "";
  const submissionId = selectedSubmission.value?.submissionId;
  if (!submissionId) return;
  const request = ++deleteRequest;
  deleteLoading.value = true;
  try {
    const preview = await previewDeleteSubmission(id, submissionId);
    if (request !== deleteRequest) return;
    deletePreview.value = preview;
    deleteKey = crypto.randomUUID();
  } catch (cause) {
    if (request === deleteRequest)
      deleteError.value = formatError(cause, "无法读取答卷删除预览。");
  } finally {
    if (request === deleteRequest) deleteLoading.value = false;
  }
}

async function deleteSelectedSubmission() {
  const paper = selectedSubmission.value;
  const preview = deletePreview.value;
  if (
    !paper?.submissionId ||
    !preview ||
    deletingSubmission.value ||
    remoteBusy.value
  )
    return;
  deletingSubmission.value = true;
  remoteBusy.value = true;
  deleteError.value = "";
  try {
    const result = await confirmDeleteSubmission(
      paper.id,
      paper.submissionId,
      preview.deleteToken,
      deleteKey,
    );
    remoteList.value = remoteList.value.filter((item) => item.id !== paper.id);
    if (remoteResult.value?.assessmentId === paper.id) {
      remoteResult.value = null;
      resultPaper.value = null;
      requestSequence++;
    }
    remoteNotice.value = "已删除答卷并重算测量指标，当前正式计划保持不变。";
    showToast("已删除答卷");
    if (result.planImpact.reviewSuggested) {
      const reasons = formatPlanImpactReasons(result.planImpact.reasons);
      remoteNotice.value += reasons.length
        ? reasons.join("、") + "，建议检查复习计划。"
        : "建议检查复习计划。";
    }
    reload.value++;
    deleteDialog.value?.close();
  } catch (cause) {
    deleteError.value = formatError(cause, "删除答卷失败，请重试。");
    if (
      cause instanceof ApiError &&
      ["DELETE_PREVIEW_STALE", "VERSION_CONFLICT"].includes(cause.code)
    )
      deletePreview.value = undefined;
  } finally {
    deletingSubmission.value = false;
    remoteBusy.value = false;
  }
}

const dirtyMastery = computed(() =>
  remoteMastery.value.filter((item) => isSelfDirty(item)),
);

const canSaveMastery = computed(
  () =>
    !remoteBusy.value &&
    !loading.value &&
    !masteryError.value &&
    dirtyMastery.value.length > 0 &&
    !dirtyMastery.value.some((item) => conflicts.value[item.knowledgePointId]),
);

async function handleSaveAllSelfAssessments() {
  if (!canSaveMastery.value) return;
  const courseId = selected.value?.id;
  let needsRefresh = false;
  const changes = dirtyMastery.value.map((item) => {
    const score = parseSelfScore(item.knowledgePointId);
    return { item, score };
  });
  const invalid = changes.find(
    ({ score }) =>
      score !== null && (!Number.isFinite(score) || score < 0 || score > 100),
  );
  if (invalid) {
    remoteError.value = `${knowledgeTitles.value[invalid.item.knowledgePointId] ?? "知识点"}的自评分须在 0 至 100 之间。`;
    return;
  }

  remoteBusy.value = true;
  remoteError.value = "";
  remoteNotice.value = "正在逐项保存自评；未成功的输入会保留。";
  let saved = 0;
  const failures: string[] = [];
  let shouldReviewPlan = false;
  const reviewReasons = new Set<string>();
  try {
    for (const { item, score } of changes) {
      if (selected.value?.id !== courseId) return;
      try {
        const res = await saveSelfAssessment(
          item.knowledgePointId,
          item.revision,
          score,
        );
        if (selected.value?.id !== courseId) return;
        remoteMastery.value = remoteMastery.value.map((current) =>
          current.knowledgePointId === item.knowledgePointId
            ? res.mastery
            : current,
        );
        selfScores.value[item.knowledgePointId] =
          res.mastery.selfAssessment === null
            ? ""
            : String(res.mastery.selfAssessment);
        saved++;
        if (res.planImpact.reviewSuggested) {
          shouldReviewPlan = true;
          res.planImpact.reasons.forEach((reason) => reviewReasons.add(reason));
        }
      } catch (cause) {
        if (selected.value?.id !== courseId) return;
        if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT") {
          conflicts.value[item.knowledgePointId] = true;
          needsRefresh = true;
        }
        failures.push(
          `${knowledgeTitles.value[item.knowledgePointId] ?? "知识点"}（${formatError(cause, "请求失败")}）`,
        );
      }
    }
    if (needsRefresh && courseId) {
      try {
        const fresh = await listMastery(courseId);
        if (selected.value?.id !== courseId) return;
        mergeMastery(fresh);
      } catch {
        if (courseId !== selected.value?.id) return;
        masteryError.value = "最新掌握记录读取失败。";
      }
    }
    if (failures.length) {
      remoteError.value = `已保存 ${saved}/${changes.length} 项；以下项目未保存，请检查后重试：${failures.join("、")}。输入已保留。`;
      remoteNotice.value = "";
    } else {
      const reasons = formatPlanImpactReasons([...reviewReasons]);
      remoteNotice.value = shouldReviewPlan
        ? `已保存全部 ${saved} 项自评；建议检查计划${reasons.length ? `：${reasons.join("；")}` : "。"}`
        : `已保存全部 ${saved} 项自评。`;
      showToast(`已保存 ${saved} 项自评`);
    }
  } finally {
    remoteBusy.value = false;
  }
}

const selfAssessmentPresets = [
  { label: "薄弱", score: 25 },
  { label: "一般", score: 55 },
  { label: "掌握", score: 80 },
  { label: "熟练", score: 95 },
] as const;

const masteryFilter = ref<"all" | "unrated" | "weak">("all");
watch(
  () => route.query.filter,
  (filter) => {
    masteryFilter.value = filter === "weak" ? "weak" : "all";
  },
  { immediate: true },
);
watch(
  () => route.query.kind,
  (kind) => {
    generateKind.value = kind === "retest" ? "retest" : "diagnostic";
  },
  { immediate: true },
);
watch(
  [() => route.query.result, () => selected.value?.id],
  ([resultId, courseId]) => {
    if (
      !mockEnabled &&
      typeof resultId === "string" &&
      resultId &&
      courseId &&
      remoteResult.value?.assessmentId !== resultId
    ) {
      void openResult(resultId);
    }
  },
  { immediate: true },
);
const unratedMasteryCount = computed(
  () =>
    remoteMastery.value.filter((item) => item.selfAssessment === null).length,
);
const weakMasteryCount = computed(
  () =>
    remoteMastery.value.filter((item) => {
      const score = item.measuredScore ?? item.selfAssessment;
      return score !== null && score < weakThreshold;
    }).length,
);
const filteredMastery = computed(() => {
  const term = masterySearch.value.trim().toLowerCase();
  return remoteMastery.value.filter((item) => {
    if (conflicts.value[item.knowledgePointId]) return true;
    if (masteryFilter.value === "unrated" && item.selfAssessment !== null)
      return false;
    if (masteryFilter.value === "weak") {
      const score = item.measuredScore ?? item.selfAssessment;
      if (score === null || score >= weakThreshold) return false;
    }
    if (!term) return true;
    const label = (
      knowledgeTitles.value[item.knowledgePointId] ?? item.knowledgePointId
    ).toLowerCase();
    return label.includes(term);
  });
});

function discardMasteryChanges() {
  for (const item of remoteMastery.value) {
    selfScores.value[item.knowledgePointId] = String(item.selfAssessment ?? "");
    delete conflicts.value[item.knowledgePointId];
  }
  remoteError.value = "";
}

const unansweredRemoteCount = computed(() => {
  if (!remoteAssessment.value) return 0;
  return remoteAssessment.value.questions.filter(
    (q) => !remoteAnswers.value[q.id],
  ).length;
});

function parseSelfScore(pointId: string) {
  const raw = selfScores.value[pointId]?.trim() ?? "";
  return raw === "" ? null : Number(raw);
}

function isSelfDirty(item: Schema["Mastery"]) {
  return parseSelfScore(item.knowledgePointId) !== item.selfAssessment;
}

function pickSelfPreset(pointId: string, score: number) {
  selfScores.value[pointId] = String(score);
}

const assessmentKinds: Record<Schema["AssessmentKind"], string> = {
  diagnostic: "诊断测评",
  retest: "复测",
};
const assessmentStatuses: Record<Schema["AssessmentStatus"], string> = {
  ready: "待作答",
  submitted: "已提交",
  deleted: "已删除",
};
const planningBasisLabels: Record<Schema["PlanningBasis"], string> = {
  measurement: "测评测量",
  self_assessment: "学习者自评",
  unknown: "未测量",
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
  else
    void router.push({
      path: "/learning",
      query: { course: selected.value?.id },
    });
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
    missedQuestionIds: questions.value
      .filter((question) => answers.value[question.id] !== question.answer)
      .map((question) => question.id),
  };
  status.value = "result";
}
const courseOptions = computed(() =>
  courses.value.map((course) => ({ value: course.id, label: course.name })),
);
const masteryPageSize = 10;
const masteryPage = ref(1);
const masteryJump = ref<number | string>(1);
function jumpToMasteryPage() {
  const page = Number(masteryJump.value);
  if (Number.isInteger(page) && page >= 1 && page <= masteryPageCount.value) {
    masteryPage.value = page;
  }
}
watch(masteryPage, (page) => {
  masteryJump.value = page;
});
const masteryPageCount = computed(() =>
  Math.max(1, Math.ceil(filteredMastery.value.length / masteryPageSize)),
);
const paginatedMastery = computed(() => {
  const start = (masteryPage.value - 1) * masteryPageSize;
  return filteredMastery.value.slice(start, start + masteryPageSize);
});
watch([masterySearch, masteryFilter, () => selected.value?.id], () => {
  masteryPage.value = 1;
  masteryJump.value = 1;
});
watch(masteryPageCount, (count) => {
  masteryPage.value = Math.min(masteryPage.value, count);
});

const assessmentKindOptions = [
  { value: "diagnostic", label: "诊断测评" },
  { value: "retest", label: "复测" },
] as const;
</script>

<template>
  <section aria-labelledby="assessment-title">
    <header class="ep-page-head">
      <div>
        <h1 id="assessment-title">
          {{
            remoteResult || (mockEnabled && status === "result")
              ? "诊断结果"
              : remoteAssessment || (mockEnabled && status === "answering")
                ? selected?.name + " · " + title
                : "诊断测评"
          }}
        </h1>
      </div>
      <div class="ep-actions">
        <button
          v-if="!mockEnabled && remoteResult"
          type="button"
          @click="remoteResult = null"
        >
          返回测评中心
        </button>
        <label v-if="courses.length" class="ep-course-select"
          >当前课程
          <AppSelect
            :model-value="selected?.id ?? ''"
            :options="courseOptions"
            :disabled="remoteBusy"
            aria-label="当前课程"
            @change="changeCourse(String($event))"
          />
        </label>
      </div>
    </header>
    <p v-if="courseError" class="ep-error" role="alert">{{ courseError }}</p>

    <template v-if="!mockEnabled">
      <p v-if="loading" role="status">正在加载测评与掌握度…</p>
      <p v-if="pendingJobId" id="assessment-job" role="status">
        出题任务状态 · {{ pendingJobStatus || "正在获取进度…" }}
      </p>
      <p v-if="remoteNotice" role="status">{{ remoteNotice }}</p>
      <p v-if="remoteError" class="ep-error" role="alert">
        {{ remoteError }}
        <button type="button" @click="reload++">重新读取记录</button>
      </p>

      <article
        v-if="selected && !remoteAssessment && !remoteResult"
        class="ep-card assessment-entry"
      >
        <div class="ep-fields">
          <header class="ep-card-head">
            <div class="ep-row">
              <span class="ep-metric-icon"><Aim aria-hidden="true" /></span>
              <h2>
                {{ generateKind === "retest" ? "复测" : title }} ·
                {{ generateCount || "—" }} 题
              </h2>
            </div>
            <span class="ep-badge">{{
              decisionLabels[selected.diagnosticDecision]
            }}</span>
          </header>
          <p v-if="targets.length" class="ep-banner">
            仅复测 {{ targets.map((id) => knowledgeTitles[id]).join("、") }}
            <button @click="targets = []">恢复全课程</button>
          </p>
          <p class="ep-muted" v-else-if="eligiblePointCount && !knowledgeError">
            出题范围为「{{ selected.name }}」中可用于测评的
            {{ eligiblePointCount }} 个知识点。诊断可选，跳过不影响掌握度。
          </p>
          <form class="ep-actions" @submit.prevent="handleGenerateAssessment">
            <AppSelect
              v-model="generateKind"
              :disabled="remoteBusy || !!pendingJobId"
              class="assessment-kind-select"
              :options="assessmentKindOptions"
              aria-label="测评类型"
            />
            <label class="quiz-count"
              >题量<input
                v-model.number="generateCount"
                @input="customCount = true"
                :disabled="remoteBusy || !!pendingJobId"
                type="number"
                min="1"
                max="20"
                class="ep-control assessment-count-input"
                aria-label="题量"
                required
              />题</label
            >
            <a v-if="pendingJobId" class="ep-button" href="#assessment-job"
              >正在生成 · 查看进度</a
            >
            <button
              v-else
              class="primary"
              type="submit"
              :disabled="
                remoteBusy || loading || !!knowledgeError || !eligiblePointCount
              "
            >
              {{
                generateCount ? "生成 " + generateCount + " 道题" : "生成测评"
              }}
            </button>
            <ConsentAction
              ref="assessmentConsent"
              :action="
                !pendingJobId &&
                !remoteBusy &&
                !knowledgeError &&
                eligiblePointCount &&
                Number.isInteger(generateCount) &&
                generateCount >= 1 &&
                generateCount <= 20
                  ? '生成 ' + generateCount + ' 道题'
                  : undefined
              "
              :request-key="
                JSON.stringify([
                  generateKind,
                  generateCount,
                  selected.revision,
                  targets,
                ])
              "
              @proceed="handleGenerateAssessment"
              purpose="assessment_generation"
              :courses="[selected]"
              @granted="assessmentConsentGranted"
              ><Lock
                class="ep-icon"
                aria-hidden="true"
              />模型授权</ConsentAction
            >
          </form>
          <div class="ep-actions decision-options">
            <RouterLink
              v-if="selected.diagnosticDecision !== 'undecided'"
              class="ep-button"
              :to="{ path: '/learning', query: { course: selected.id } }"
              >继续复习</RouterLink
            >
            <template v-if="selected.diagnosticDecision === 'undecided'">
              <button
                type="button"
                :disabled="remoteBusy"
                @click="saveRemoteDecision('deferred')"
              >
                先阅读，稍后决定
              </button>
              <button
                type="button"
                :disabled="remoteBusy"
                @click="saveRemoteDecision('skipped')"
              >
                跳过本次诊断
              </button></template
            >
            <button
              v-if="
                ['deferred', 'skipped'].includes(selected.diagnosticDecision)
              "
              type="button"
              :disabled="remoteBusy"
              @click="saveRemoteDecision('undecided')"
            >
              重置选择
            </button>
          </div>
          <p v-if="assessmentConsentRecovery" class="ep-hint" role="status">
            当前课程需要出题授权，可在授权窗口直接生成测评。
          </p>
          <p v-if="knowledgeError" class="ep-error" role="alert">
            {{ knowledgeError }}
            <button type="button" @click="reload++">重试读取</button>
          </p>
          <p v-else-if="eligiblePointCount === 0" class="ep-hint">
            {{
              pointCount
                ? "当前范围内没有可用于出题的知识点。"
                : "当前课程还没有知识点。"
            }}
            <RouterLink
              :to="
                pointCount
                  ? '/materials#knowledge-review'
                  : '/materials#upload-material'
              "
              >{{ pointCount ? "检查测评范围" : "查看或上传资料" }}</RouterLink
            >
          </p>
        </div>
      </article>

      <div v-if="remoteAssessment" class="quiz-layout">
        <form class="ep-card quiz-panel" @submit.prevent="handleSubmitRemote">
          <h2>
            正在作答 · {{ assessmentKinds[remoteAssessment.kind] }}（{{
              remoteAssessment.questionCount
            }}
            题）
          </h2>
          <fieldset
            v-for="(question, index) in remoteAssessment.questions"
            :id="'remote-question-' + question.id"
            :key="question.id"
            class="ep-fieldset"
          >
            <legend>
              <span class="question-num">{{ index + 1 }}</span
              >{{ question.stem }}
            </legend>
            <ul class="ep-list">
              <li v-for="option in question.options" :key="option.id">
                <label>
                  <input
                    v-model="remoteAnswers[question.id]"
                    type="radio"
                    :disabled="remoteBusy"
                    :name="question.id"
                    :value="option.id"
                  />
                  <i class="option-key" aria-hidden="true">{{ option.id }}</i>
                  <span>{{ option.text }}</span>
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
              {{
                unansweredRemoteCount > 0
                  ? `提交答卷（还差 ${unansweredRemoteCount} 题）`
                  : "提交答卷"
              }}
            </button>
            <button
              type="button"
              :disabled="remoteBusy"
              @click="
                remoteAssessment = null;
                remoteNotice = Object.keys(remoteAnswers).length
                  ? '可从下方测评历史继续作答。'
                  : '';
              "
            >
              {{
                Object.keys(remoteAnswers).length ? "稍后继续" : "返回测评中心"
              }}
            </button>
          </div>
        </form>
        <QuestionMap
          :questions="remoteAssessment.questions"
          :answers="remoteAnswers"
          prefix="remote-question-"
        />
      </div>

      <template v-if="remoteResult">
        <div class="result-layout">
          <article class="ep-card result-score">
            <div
              class="score-ring"
              :style="{ '--score': (remoteResult.score ?? 0) + '%' }"
            >
              <div>
                <strong>{{ remoteResult.score ?? "—" }}</strong
                ><span>测评得分</span>
              </div>
            </div>
            <h2>测评已提交</h2>
            <p>
              {{ remoteResult.correctCount }} /
              {{ remoteResult.validQuestionCount }} 道有效题答对
            </p>
            <div class="ep-actions">
              <RouterLink
                class="ep-button primary"
                :to="{ path: '/learning', query: { course: selected?.id } }"
                >开始复习</RouterLink
              >
              <button
                type="button"
                class="retake-button"
                :disabled="remoteBusy"
                @click="handleRetake"
              >
                重新答题
              </button>
            </div>
          </article>
          <article class="ep-card result-mastery-card">
            <h2>知识点测量结果</h2>
            <template
              v-for="change in remoteResult.masteryUpdates"
              :key="change.knowledgePointId"
              ><p
                v-if="change.knowledgePointId in previousScores"
                class="ep-muted"
              >
                {{ knowledgeTitles[change.knowledgePointId] }} · 测量分
                {{ previousScores[change.knowledgePointId] ?? "未测" }} →
                {{ change.measuredScore ?? "未测" }}
              </p></template
            >
            <p v-if="!remoteResult.masteryUpdates.length" class="ep-empty">
              本次未产生新的知识点测量记录。
            </p>
            <ul v-else class="ep-list result-mastery-list">
              <li
                v-for="item in remoteResult.masteryUpdates"
                :key="item.knowledgePointId"
                class="ep-row-card"
              >
                <div class="ep-card-head">
                  <strong>{{
                    knowledgeTitles[item.knowledgePointId] ??
                    "知识点 " + item.knowledgePointId
                  }}</strong
                  ><span>{{ item.measuredScore ?? "待评估" }}</span>
                </div>
                <progress
                  v-if="item.measuredScore !== null"
                  class="ep-meter"
                  aria-label="知识点测量分数"
                  :value="item.measuredScore"
                  max="100"
                />
              </li>
            </ul>
            <p class="ep-banner">已记录本次测量结果</p>
          </article>
        </div>
        <article class="ep-card ep-fields review-card">
          <h2>
            测评结果 · {{ remoteResult.score ?? "待评估" }} 分（{{
              remoteResult.correctCount
            }}
            / {{ remoteResult.validQuestionCount }}）
          </h2>
          <label
            ><input v-model="wrongOnly" type="checkbox" /> 只看错题（{{
              remoteResult.questionResults.filter((q) => q.isCorrect === false)
                .length
            }}）</label
          >
          <ul class="ep-list ep-scroll-list" aria-label="逐题解析">
            <li
              v-for="(qr, idx) in remoteResult.questionResults"
              v-show="!wrongOnly || qr.isCorrect === false"
              :key="qr.questionId"
              class="ep-row-card ep-fields review-answer"
              :data-correct="
                qr.isCorrect === null ? 'pending' : String(qr.isCorrect)
              "
            >
              <div class="ep-card-head review-q-head">
                <div class="ep-row review-q-title">
                  <span class="question-num">{{ idx + 1 }}</span>
                  <strong>{{
                    knowledgeTitles[qr.knowledgePointId] ?? "关联知识点"
                  }}</strong>
                </div>
                <div class="ep-row review-q-status">
                  <span class="review-q-choice">
                    已选 <strong>{{ qr.selectedOptionId }}</strong> · 正确
                    <strong>{{ qr.correctOptionId }}</strong>
                  </span>
                  <span
                    class="ep-badge"
                    :data-state="
                      qr.isCorrect === true
                        ? 'ready'
                        : qr.isCorrect === false
                          ? 'failed'
                          : 'pending'
                    "
                  >
                    {{
                      qr.isCorrect === null
                        ? "待复核/排除计分"
                        : qr.isCorrect
                          ? "正确"
                          : "错误"
                    }}
                  </span>
                </div>
              </div>
              <div
                v-if="resultQuestionsById[qr.questionId]"
                class="review-q-stem"
              >
                <KnowledgeText
                  :text="resultQuestionsById[qr.questionId].stem"
                />
              </div>
              <ul
                v-if="resultQuestionsById[qr.questionId]?.options.length"
                class="ep-list review-options"
              >
                <li
                  v-for="opt in resultQuestionsById[qr.questionId].options"
                  :key="opt.id"
                  class="review-option"
                  :data-state="
                    opt.id === qr.correctOptionId
                      ? 'correct'
                      : opt.id === qr.selectedOptionId && qr.isCorrect === false
                        ? 'wrong'
                        : undefined
                  "
                >
                  <i class="option-key" aria-hidden="true">{{ opt.id }}</i>
                  <span class="review-option-text">{{ opt.text }}</span>
                  <span
                    v-if="
                      opt.id === qr.correctOptionId &&
                      opt.id === qr.selectedOptionId
                    "
                    class="review-option-tag"
                    >已选正确</span
                  >
                  <span
                    v-else-if="opt.id === qr.correctOptionId"
                    class="review-option-tag"
                    >正确答案</span
                  >
                  <span
                    v-else-if="opt.id === qr.selectedOptionId"
                    class="review-option-tag"
                    >你的选择</span
                  >
                </li>
              </ul>
              <div class="review-explanation">
                <span class="review-explanation-label">解析</span>
                <KnowledgeText :text="qr.explanation" />
              </div>
              <div
                v-if="
                  (qr.isCorrect === false &&
                    eligibleIds.includes(qr.knowledgePointId)) ||
                  qr.sources.length
                "
                class="ep-actions review-q-links"
              >
                <button
                  v-if="
                    qr.isCorrect === false &&
                    eligibleIds.includes(qr.knowledgePointId)
                  "
                  type="button"
                  class="ep-btn-sm tone-teal"
                  :disabled="remoteBusy || !!pendingJobId"
                  @click="prepareRetest([qr.knowledgePointId])"
                >
                  复测该知识点
                </button>
                <template v-for="source in qr.sources" :key="source.chunkId">
                  <RouterLink
                    v-if="source.valid"
                    class="ep-button ep-btn-sm"
                    :to="{
                      path: '/learning',
                      query: {
                        course: selected?.id,
                        material: source.materialId,
                        page: source.page,
                        chunk: source.chunkId,
                      },
                    }"
                    >{{ source.fileName }} · P.{{ source.page }}</RouterLink
                  >
                  <span v-else class="ep-badge"
                    >来源已失效 · P.{{ source.page }}</span
                  >
                </template>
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
                  提交题目反馈
                </button>
              </div>
            </li>
          </ul>
        </article>
      </template>

      <article v-if="!selected && !courseError && !loading" class="ep-card">
        <h2>先选择一门课程</h2>
        <div class="ep-actions">
          <RouterLink class="ep-button primary" to="/courses"
            >前往我的课程</RouterLink
          >
        </div>
      </article>
      <WrongBook
        v-if="selected && !remoteAssessment"
        :key="selected.id"
        :course="selected.id"
        :records="remoteList"
        :titles="knowledgeTitles"
        :eligible="eligibleIds"
        :disabled="remoteBusy || !!pendingJobId"
        @retest="prepareRetest"
      />
      <div v-if="selected && !remoteAssessment" class="assessment-lower">
        <article class="ep-card assessment-history-card">
          <header class="ep-card-head">
            <div class="ep-row">
              <h2>测评历史</h2>
              <select
                class="ep-control"
                style="width: auto"
                aria-label="测评来源"
                v-model="historySource"
              >
                <option value="all">全部来源</option>
                <option value="quiz">学习后测验</option>
                <option value="other">其他测评</option>
              </select>
              <span v-if="remoteList.length" class="ep-badge">
                {{ remoteList.length }} 条
              </span>
            </div>
            <button
              type="button"
              class="ep-btn-sm tone-danger"
              :disabled="!submittedPapers.length || remoteBusy || loading"
              @click="openDeleteDialog"
            >
              删除答卷
            </button>
          </header>
          <dialog
            ref="deleteDialog"
            class="ep-dialog assessment-delete-dialog"
            aria-labelledby="delete-submission-title"
            @cancel="deletingSubmission && $event.preventDefault()"
            @close="resetDeletion"
          >
            <header class="ep-dialog-header">
              <h2 id="delete-submission-title">删除答卷</h2>
              <p>选择一份已提交的答卷。删除后无法恢复。</p>
            </header>
            <fieldset
              class="assessment-delete-options"
              :disabled="deletingSubmission"
            >
              <legend>要删除的答卷</legend>
              <div class="assessment-delete-list">
                <label
                  v-for="paper in submittedPapers"
                  :key="paper.id"
                  class="assessment-delete-option"
                  :data-selected="deleteChoice === paper.id"
                >
                  <input
                    type="radio"
                    name="assessment-submission"
                    :value="paper.id"
                    :checked="deleteChoice === paper.id"
                    @change="loadDeletionPreview(paper.id)"
                  />
                  <span class="assessment-delete-detail">
                    <strong>{{
                      assessmentKinds[paper.kind] ?? paper.kind
                    }}</strong>
                    <small class="ep-muted">
                      {{
                        new Date(paper.createdAt).toLocaleString("zh-CN", {
                          hour12: false,
                        })
                      }}
                    </small>
                  </span>
                  <span class="ep-badge">{{ paper.questionCount }} 题</span>
                </label>
              </div>
            </fieldset>
            <p v-if="deleteLoading" role="status">正在读取删除影响…</p>
            <p v-if="deleteError" class="ep-error" role="alert">
              {{ deleteError }}
              <button
                v-if="deleteChoice && !deletePreview"
                type="button"
                :disabled="deleteLoading"
                @click="loadDeletionPreview(deleteChoice)"
              >
                重试读取
              </button>
            </p>
            <ul
              v-if="deletePreview?.warnings.length"
              class="assessment-delete-impact ep-list"
            >
              <li v-for="message in deletePreview.warnings" :key="message">
                {{ message }}
              </li>
            </ul>
            <footer class="ep-dialog-actions">
              <button
                type="button"
                :disabled="deletingSubmission"
                @click="deleteDialog?.close()"
              >
                取消
              </button>
              <button
                type="button"
                class="tone-danger"
                :disabled="!deletePreview || deletingSubmission || remoteBusy"
                @click="deleteSelectedSubmission"
              >
                {{ deletingSubmission ? "正在删除…" : "确认删除" }}
              </button>
            </footer>
          </dialog>
          <p
            v-if="!remoteList.length && !remoteError && !loading"
            class="ep-empty"
          >
            暂无测评记录。
          </p>
          <ul v-else class="ep-list history-grid ep-scroll-list">
            <li
              v-for="item in remoteList.filter(
                (p) =>
                  historySource === 'all' ||
                  (historySource === 'quiz') === isLearningQuiz(p.id),
              )"
              :key="item.id"
              class="ep-row-card ep-card-head history-item"
            >
              <div class="ep-row">
                <strong>{{
                  isLearningQuiz(item.id)
                    ? "学习后测验"
                    : (assessmentKinds[item.kind] ?? item.kind)
                }}</strong>
                <span class="ep-muted">{{ item.questionCount }} 题</span>
                <span
                  class="ep-badge"
                  :data-state="
                    item.status === 'submitted'
                      ? 'ready'
                      : item.status === 'ready'
                        ? 'pending'
                        : undefined
                  "
                  >{{ assessmentStatuses[item.status] ?? item.status }}</span
                >
              </div>
              <button
                v-if="item.status === 'ready'"
                type="button"
                class="ep-btn-sm tone-indigo"
                @click="openAssessment(item.id)"
              >
                {{ findDraft(selected.id, item.id) ? "继续作答" : "开始作答" }}
              </button>
              <button
                v-if="item.status === 'submitted'"
                type="button"
                class="ep-btn-sm tone-indigo"
                @click="openResult(item.id)"
              >
                查看结果与解析
              </button>
            </li>
          </ul>
        </article>

        <article class="ep-card assessment-mastery-card">
          <div id="mastery" class="mastery-section-head">
            <div class="mastery-title-group">
              <div class="ep-row">
                <h2>知识点掌握与自评</h2>
                <span
                  v-if="dirtyMastery.length"
                  class="ep-badge"
                  data-state="pending"
                  role="status"
                  >有 {{ dirtyMastery.length }} 项未保存修改</span
                >
              </div>
              <p v-if="remoteMastery.length" class="ep-muted mastery-save-hint">
                点选档位或微调 0–100 分可连续编辑，统一点击“保存全部”生效。
              </p>
            </div>
            <div v-if="remoteMastery.length" class="mastery-head-actions">
              <input
                v-model="masterySearch"
                type="search"
                class="ep-control mastery-search"
                aria-label="筛选知识点"
                placeholder="筛选知识点…"
              />
              <div
                class="ep-tabs mastery-filter-tabs"
                role="group"
                aria-label="筛选掌握记录"
              >
                <button
                  type="button"
                  :aria-pressed="masteryFilter === 'all'"
                  @click="masteryFilter = 'all'"
                >
                  全部 {{ remoteMastery.length }}
                </button>
                <button
                  type="button"
                  :aria-pressed="masteryFilter === 'unrated'"
                  @click="masteryFilter = 'unrated'"
                >
                  未自评 {{ unratedMasteryCount }}
                </button>
                <button
                  type="button"
                  :aria-pressed="masteryFilter === 'weak'"
                  @click="masteryFilter = 'weak'"
                >
                  薄弱项 {{ weakMasteryCount }}
                </button>
              </div>
              <button
                type="button"
                class="primary"
                :disabled="!canSaveMastery"
                @click="handleSaveAllSelfAssessments"
              >
                {{
                  remoteBusy && remoteNotice.startsWith("正在逐项保存")
                    ? "正在保存…"
                    : `保存全部${dirtyMastery.length ? `（${dirtyMastery.length}）` : ""}`
                }}
              </button>
            </div>
          </div>
          <p v-if="masteryError" class="ep-error" role="alert">
            {{ masteryError }}
            <button type="button" @click="reload++">重试读取</button>
          </p>
          <p
            v-if="!masteryError && !remoteMastery.length && !loading"
            class="ep-empty"
          >
            暂无掌握记录。
          </p>
          <p
            v-else-if="!masteryError && !loading && !filteredMastery.length"
            class="ep-empty"
          >
            当前筛选条件下无记录。
          </p>
          <ul v-else class="ep-list mastery-list">
            <li
              v-for="item in paginatedMastery"
              :key="item.knowledgePointId"
              class="ep-row-card mastery-card"
              :data-dirty="isSelfDirty(item)"
            >
              <div class="mastery-card-head">
                <div class="mastery-card-title-wrap">
                  <strong class="mastery-card-title">{{
                    knowledgeTitles[item.knowledgePointId] ??
                    "知识点 " + item.knowledgePointId
                  }}</strong>
                  <span
                    v-if="isSelfDirty(item)"
                    class="mastery-dirty-dot"
                    title="尚未保存"
                    >未保存</span
                  >
                </div>
                <div class="mastery-meta">
                  <span
                    class="mastery-measured"
                    :data-measured="item.measuredScore !== null"
                    >测验
                    {{
                      item.measuredScore === null
                        ? "未测"
                        : item.measuredScore + " 分"
                    }}</span
                  >
                  <span class="mastery-basis"
                    >·
                    {{
                      planningBasisLabels[item.planningBasis] ??
                      item.planningBasis
                    }}</span
                  >
                </div>
              </div>
              <div
                v-if="
                  conflicts[item.knowledgePointId] &&
                  !masteryError &&
                  !remoteBusy
                "
                class="ep-banner"
                role="status"
              >
                自评已被更新。你的输入：{{
                  selfScores[item.knowledgePointId] || "未自评"
                }}，最新已存：{{ item.selfAssessment ?? "未自评" }}。
                <button type="button" @click="resolveScore(item, false)">
                  保留我的输入
                </button>
                <button type="button" @click="resolveScore(item, true)">
                  采用已存分数
                </button>
              </div>
              <div class="mastery-control-bar">
                <div class="mastery-presets" role="group" aria-label="快捷自评">
                  <button
                    v-for="preset in selfAssessmentPresets"
                    :key="preset.score"
                    type="button"
                    class="mastery-preset-btn"
                    :aria-pressed="
                      selfScores[item.knowledgePointId]?.trim() ===
                      String(preset.score)
                    "
                    :disabled="remoteBusy"
                    @click="pickSelfPreset(item.knowledgePointId, preset.score)"
                  >
                    {{ preset.label }} {{ preset.score }}
                  </button>
                </div>
                <div class="mastery-input-group">
                  <input
                    :value="selfScores[item.knowledgePointId]"
                    :disabled="remoteBusy"
                    @input="
                      selfScores[item.knowledgePointId] = (
                        $event.target as HTMLInputElement
                      ).value
                    "
                    type="number"
                    min="0"
                    max="100"
                    class="ep-control mastery-num"
                    aria-label="自评分数"
                    placeholder="0-100"
                  />
                  <button
                    v-if="selfScores[item.knowledgePointId]?.trim()"
                    type="button"
                    class="mastery-clear-btn"
                    :disabled="remoteBusy"
                    @click="selfScores[item.knowledgePointId] = ''"
                  >
                    清空
                  </button>
                </div>
              </div>
            </li>
          </ul>
          <nav
            v-if="masteryPageCount > 1"
            class="ep-actions mastery-pagination"
            aria-label="知识点分页"
          >
            <button
              type="button"
              :disabled="masteryPage === 1"
              @click="masteryPage--"
            >
              上一页
            </button>
            <span class="ep-muted" aria-live="polite">
              第 {{ masteryPage }} / {{ masteryPageCount }} 页 ·
              {{ filteredMastery.length }} 项
            </span>
            <button
              type="button"
              :disabled="masteryPage === masteryPageCount"
              @click="masteryPage++"
            >
              下一页
            </button>
            <form class="mastery-jump" @submit.prevent="jumpToMasteryPage">
              <label for="mastery-jump-page">跳至</label>
              <input
                id="mastery-jump-page"
                v-model="masteryJump"
                class="ep-control"
                type="number"
                inputmode="numeric"
                min="1"
                :max="masteryPageCount"
                step="1"
                required
                aria-label="跳转页码"
              />
              <button type="submit">跳转</button>
            </form>
          </nav>
          <div
            v-if="dirtyMastery.length"
            class="mastery-sticky-bar"
            role="region"
            aria-label="保存自评修改"
          >
            <span class="mastery-sticky-status">
              <i aria-hidden="true"></i>
              有 {{ dirtyMastery.length }} 项自评修改尚未保存
            </span>
            <div class="ep-actions">
              <button
                type="button"
                class="ep-btn-sm"
                :disabled="remoteBusy"
                @click="discardMasteryChanges"
              >
                撤销修改
              </button>
              <button
                type="button"
                class="primary ep-btn-sm"
                :disabled="!canSaveMastery"
                @click="handleSaveAllSelfAssessments"
              >
                {{
                  remoteBusy && remoteNotice.startsWith("正在逐项保存")
                    ? "正在保存…"
                    : `保存全部（${dirtyMastery.length}）`
                }}
              </button>
            </div>
          </div>
        </article>
      </div>
    </template>

    <div
      v-else-if="selected && questions.length && status === 'intro'"
      class="assessment-intro-grid"
    >
      <article class="ep-card assessment-entry">
        <div class="assessment-intro-content">
          <header class="ep-card-head">
            <div class="ep-row">
              <span class="ep-metric-icon"><Aim aria-hidden="true" /></span>
              <h2>{{ title }}</h2>
            </div>
            <span class="ep-badge">按需参加</span>
          </header>
          <p class="ep-row">
            <Timer class="ep-icon" aria-hidden="true" />
            {{ questions.length }} 道演示题 · 约
            {{ questions.length === 2 ? 3 : 5 }} 分钟
          </p>
          <p v-if="demoAttempts[selected.id]?.decision === 'deferred'">
            已暂缓诊断
          </p>
          <p v-else-if="demoAttempts[selected.id]?.decision === 'skipped'">
            已跳过诊断
          </p>
          <div class="ep-actions">
            <button type="button" class="tone-teal" @click="decide('deferred')">
              <Document class="ep-icon" aria-hidden="true" />先阅读，稍后决定
            </button>
            <button type="button" class="tone-amber" @click="decide('skipped')">
              跳过本次诊断
            </button>
            <button
              class="primary"
              type="button"
              @click="decide('participating')"
            >
              参加{{ title }}
            </button>
          </div>
        </div>
      </article>
      <aside class="ep-card">
        <h2>测评历史</h2>
        <p
          v-if="demoAttempts[selected.id]?.measuredScore != null"
          class="ep-row-card"
        >
          最近演示测评 · {{ demoAttempts[selected.id]?.measuredScore }} 分
        </p>
        <p v-else class="ep-empty">暂无测评记录</p>
        <div class="ep-actions">
          <RouterLink class="ep-button tone-indigo" to="/progress"
            >查看学习进度</RouterLink
          >
        </div>
      </aside>
    </div>
    <div v-else-if="mockEnabled && status === 'answering'" class="quiz-layout">
      <form class="ep-card quiz-panel" @submit.prevent="submit">
        <fieldset
          v-for="(question, index) in questions"
          :id="'demo-question-' + question.id"
          :key="question.id"
          class="ep-fieldset"
        >
          <legend>
            <span class="question-num">{{ index + 1 }}</span
            >{{ question.stem }}
          </legend>
          <ul class="ep-list">
            <li v-for="(option, optIndex) in question.options" :key="option">
              <label
                ><input
                  v-model="answers[question.id]"
                  type="radio"
                  :name="question.id"
                  :value="optIndex"
                />
                <i class="option-key" aria-hidden="true">{{
                  String.fromCharCode(65 + optIndex)
                }}</i>
                <span>{{ option }}</span></label
              >
            </li>
          </ul>
        </fieldset>
        <div class="ep-card-head quiz-actions">
          <button type="button" @click="status = 'intro'">
            返回说明（保留作答）
          </button>
          <button class="primary" type="submit" :disabled="!result">
            提交测评
          </button>
        </div>
      </form>
      <QuestionMap
        :questions="questions"
        :answers="answers"
        prefix="demo-question-"
      />
    </div>
    <template v-else-if="mockEnabled && result && selected">
      <div class="result-layout">
        <article class="ep-card result-score">
          <div class="score-ring" :style="{ '--score': result.score + '%' }">
            <div>
              <strong>{{ result.score }}</strong
              ><span>测评得分</span>
            </div>
          </div>
          <h2>阶段测评已完成</h2>
          <p>答对 {{ result.correct }} / {{ questions.length }} 题</p>
          <button type="button" @click="retake">重新答题</button>
          <RouterLink
            class="ep-button primary"
            :to="{ path: '/learning', query: { course: selected?.id } }"
            >开始复习</RouterLink
          >
        </article>
        <article class="ep-card">
          <div class="ep-kicker">MEASUREMENT</div>
          <h2>本次测量</h2>
          <p class="ep-row">
            <CircleCheck class="ep-icon" aria-hidden="true" />{{
              selected.name
            }}
            · {{ title }}
          </p>
          <progress
            class="ep-meter"
            aria-label="本次测评得分"
            :value="result.score"
            max="100"
          />
          <p class="ep-banner">
            已保存本次测量结果。复习计划仍按当前安排执行。
          </p>
        </article>
      </div>
      <article class="ep-card review-card">
        <div class="ep-kicker">REVIEW</div>
        <h2>错题与来源回顾</h2>
        <ul class="ep-list ep-scroll-list">
          <li
            v-for="question in questions"
            :key="question.id"
            class="ep-row-card review-answer"
            :data-correct="answers[question.id] === question.answer"
          >
            <strong>{{ question.stem }}</strong>
            <div>
              作答：{{ question.options[answers[question.id] ?? -1] }} ·
              正确答案：{{ question.options[question.answer] }}
            </div>
            <RouterLink
              class="ep-button ep-btn-sm tone-teal"
              :to="{
                path: '/learning',
                query: {
                  course: selected?.id,
                  material: selected.id + '-sample',
                  page: question.page,
                },
              }"
              >查看示例页 P.{{ question.page }}</RouterLink
            >
          </li>
        </ul>
        <div class="ep-actions">
          <RouterLink
            class="ep-button primary"
            :to="{ path: '/learning', query: { course: selected?.id } }"
            >开始复习</RouterLink
          >
        </div>
      </article>
    </template>
    <p v-else class="ep-empty">当前课程暂无演示测评。</p>
  </section>
</template>

<style scoped>
.assessment-delete-dialog {
  width: min(560px, calc(100vw - 24px));
  --submission-ring: light-dark(#2854be, #9ab7ff);
}
.assessment-delete-options {
  border: 0;
  padding: 0;
  margin: 0;
  min-inline-size: 0;
}
.assessment-delete-options legend {
  font-weight: 640;
  margin-bottom: var(--space-2);
}
.assessment-delete-list {
  display: grid;
  gap: var(--space-2);
  padding: 4px;
  max-height: min(40dvh, 330px);
  overflow-y: auto;
  scrollbar-width: thin;
}
.assessment-delete-option {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: var(--space-3);
  align-items: center;
  padding: var(--space-3) var(--space-4);
  border: 2px solid var(--line);
  background: var(--surface-alt);
  border-radius: 13px;
  cursor: pointer;
}
.assessment-delete-option:hover {
  border-color: var(--soft-line);
}
.assessment-delete-option[data-selected="true"] {
  border-color: var(--submission-ring);
  background: color-mix(in srgb, var(--submission-ring) 8%, var(--surface));
}
.assessment-delete-option:has(:focus-visible) {
  outline: 2px solid var(--submission-ring);
  outline-offset: 1px;
}
.assessment-delete-option input[type="radio"] {
  width: 18px;
  height: 18px;
  min-height: 0;
  padding: 0;
  margin: 0;
  accent-color: var(--submission-ring);
}
.assessment-delete-detail {
  display: grid;
  gap: 3px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.assessment-delete-impact {
  margin-top: var(--space-3);
  padding: var(--space-3);
  background: var(--surface-alt);
  border-radius: var(--radius-control);
  color: var(--muted);
}
.mastery-pagination {
  justify-content: center;
  flex-wrap: wrap;
  margin-top: var(--space-4);
}
.mastery-jump {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
}
.mastery-jump label {
  color: var(--muted);
}
.mastery-jump .ep-control {
  width: 5rem;
}

.retake-button {
  color: var(--accent);
  border-color: currentColor;
}

.assessment-intro-grid,
.quiz-layout,
.result-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(260px, 0.75fr);
  gap: var(--space-4);
  align-items: start;
}
.quiz-layout {
  grid-template-columns: minmax(0, 1fr) 260px;
}
.result-layout {
  grid-template-columns: minmax(260px, 340px) minmax(0, 1fr);
  align-items: stretch;
  margin-bottom: 16px;
}
.assessment-intro-grid .ep-card,
.quiz-layout .ep-card,
.result-layout .ep-card {
  margin: 0;
}
.assessment-entry {
  padding: var(--space-6);
  margin-bottom: 16px;
}
.assessment-entry .ep-fields .quiz-count {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--ink);
  font-size: var(--text-body);
}
.quiz-count .assessment-count-input {
  width: 76px;
}
.assessment-entry p {
  margin: 0;
  line-height: 1.7;
}
.decision-options {
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
}
.decision-options button {
  border-color: transparent;
  background: var(--surface-alt);
  font-size: var(--text-ui);
}
.assessment-intro-content .ep-actions {
  margin-top: 14px;
}
.quiz-panel .ep-fieldset {
  border: 0;
  border-bottom: 1px solid var(--line-soft);
  border-radius: 0;
  background: transparent;
  padding: 12px 0 18px;
  scroll-margin-top: 90px;
}
.quiz-panel .ep-fieldset legend {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 15px;
  line-height: 1.75;
}
.question-num {
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-control);
  display: grid;
  place-items: center;
  color: var(--accent);
  background: var(--soft);
  font-size: var(--text-caption);
  font-weight: 650;
}
.quiz-panel .ep-fieldset .ep-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
  margin-inline-start: 34px;
}
.quiz-actions {
  margin-top: 16px;
}
.result-score {
  display: grid;
  justify-items: center;
  text-align: center;
  padding: 26px;
}
.score-ring {
  width: 148px;
  height: 148px;
  border-radius: 50%;
  padding: 13px;
  background: conic-gradient(
    var(--accent-fill) var(--score),
    var(--line-soft) 0
  );
  margin: 6px auto 16px;
}
.score-ring > div {
  height: 100%;
  border-radius: 50%;
  background: var(--surface);
  display: grid;
  place-content: center;
}
.score-ring strong {
  font-size: 34px;
  line-height: 1.1;
}
.score-ring span {
  font-size: var(--text-caption);
  color: var(--muted);
}
.review-card,
.assessment-lower {
  margin-top: 20px;
}
.assessment-lower {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
}
.assessment-lower > .ep-card {
  margin-top: 0;
}
.result-mastery-card {
  display: flex;
  flex-direction: column;
}
.result-mastery-list {
  max-height: 320px;
  overflow-y: auto;
  scrollbar-width: thin;
  padding-right: 4px;
}
.history-grid {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: 12px;
}
.history-item {
  padding: 12px 16px;
}
.review-answer {
  border-color: var(--danger-line);
}
.review-answer[data-correct="true"] {
  border-color: var(--teal-line);
}
.review-answer[data-correct="pending"] {
  border-color: var(--amber-line);
}
.review-q-head {
  gap: 8px 12px;
}
.review-q-title {
  gap: 8px;
}
.review-q-status {
  gap: 8px;
}
.review-q-choice {
  color: var(--muted);
  font-size: var(--text-caption);
}
.review-q-choice strong {
  color: var(--ink);
}
.review-q-stem {
  font-size: var(--text-body);
  font-weight: 550;
  color: var(--ink);
  line-height: 1.65;
}
.review-options {
  margin-top: 2px;
  gap: 6px;
}
.review-option {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 11px;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius-control);
  background: var(--surface);
  font-size: var(--text-ui);
}
.review-option[data-state="correct"] {
  border-color: color-mix(in srgb, var(--positive) 45%, var(--line));
  background: var(--positive-soft);
}
.review-option[data-state="correct"] .option-key {
  background: var(--positive);
  color: #ffffff;
}
.review-option[data-state="wrong"] {
  border-color: color-mix(in srgb, var(--danger) 45%, var(--line));
  background: var(--danger-soft);
}
.review-option[data-state="wrong"] .option-key {
  background: var(--danger);
  color: #ffffff;
}
.review-option-text {
  flex: 1;
  min-width: 0;
}
.review-option-tag {
  flex: none;
  font-size: var(--text-caption);
  font-weight: 600;
  color: var(--muted);
}
.review-option[data-state="correct"] .review-option-tag {
  color: var(--positive);
}
.review-option[data-state="wrong"] .review-option-tag {
  color: var(--danger);
}
.review-explanation {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border-radius: var(--radius-control);
  background: var(--surface);
  border: 1px solid var(--line-soft);
}
.review-explanation-label {
  font-size: var(--text-caption);
  font-weight: 650;
  color: var(--muted);
}
.review-q-links {
  gap: 8px;
}
@media (max-width: 925px) {
  .assessment-intro-grid,
  .quiz-layout,
  .result-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 660px) {
  .quiz-panel .ep-fieldset .ep-list {
    grid-template-columns: 1fr;
  }
}
.assessment-entry h2 {
  font-size: 20px;
}
.ep-fieldset {
  padding: 12px 15px 15px;
  background: var(--surface-alt);
}
.ep-fieldset label {
  transition:
    border-color var(--ease),
    background var(--ease);
  overflow-wrap: anywhere;
  position: relative;
  display: flex;
  align-items: center;
  min-height: 50px;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  cursor: pointer;
  background: var(--surface);
  transition:
    border-color 0.15s ease,
    background 0.15s ease;
}
.ep-fieldset label input {
  position: absolute;
  opacity: 0;
  width: 1px;
  height: 1px;
}
.option-key {
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-control);
  display: grid;
  place-items: center;
  background: var(--surface-alt);
  color: var(--muted);
  font-style: normal;
  font-size: var(--text-caption);
  font-weight: 700;
}
.ep-fieldset label:hover,
.ep-fieldset label:has(input:checked) {
  border-color: var(--soft-line);
  background: var(--soft);
}
.ep-fieldset label:has(input:focus-visible) {
  outline: 3px solid color-mix(in srgb, var(--accent) 28%, transparent);
  outline-offset: 2px;
}
.ep-fieldset label:has(input:checked) .option-key {
  background: var(--accent-fill);
  color: #ffffff;
}
.mastery-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 16px;
}
.mastery-section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}
.mastery-title-group {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.mastery-head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.mastery-search {
  width: clamp(160px, 16vw, 220px);
  min-height: 34px;
  padding: 5px 10px;
}
.mastery-save-hint {
  margin: 0;
  font-size: var(--text-caption);
}
@media (max-width: 960px) {
  .mastery-list {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 760px) {
  .mastery-section-head {
    flex-direction: column;
    align-items: stretch;
  }
  .mastery-head-actions {
    justify-content: flex-start;
  }
  .mastery-search {
    width: 100%;
  }
}
.mastery-card {
  display: grid;
  gap: 10px;
  padding: 12px 14px;
  background: var(--surface);
  border-color: var(--line);
  transition:
    border-color var(--ease),
    background var(--ease);
}
.mastery-card[data-dirty="true"] {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 3%, var(--surface));
}
.mastery-card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.mastery-card-title-wrap {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  flex: 1 1 160px;
}
.mastery-card-title {
  font-size: var(--text-body);
  line-height: 1.4;
}
.mastery-dirty-dot {
  flex: none;
  font-size: 11px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  color: var(--warning);
  background: var(--warning-soft);
}
.mastery-meta {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: var(--text-caption);
  color: var(--muted);
  white-space: nowrap;
}
.mastery-measured[data-measured="true"] {
  color: var(--positive);
  background: var(--positive-soft);
  padding: 1px 7px;
  border-radius: 4px;
  font-weight: 600;
}
.mastery-filter-tabs {
  flex: none;
}
.mastery-control-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.mastery-presets {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: var(--radius-control);
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
}
.mastery-preset-btn {
  min-height: 28px !important;
  padding: 2px 9px !important;
  border: 0 !important;
  border-radius: var(--radius-sm) !important;
  font-size: var(--text-caption) !important;
  font-weight: 500 !important;
  color: var(--muted) !important;
  background: transparent !important;
}
.mastery-preset-btn:not(:disabled):hover {
  color: var(--ink) !important;
  background: var(--line-soft) !important;
}
.mastery-preset-btn[aria-pressed="true"] {
  background: var(--surface-elevated) !important;
  color: var(--accent) !important;
  font-weight: 650 !important;
  box-shadow:
    0 0 0 1px var(--soft-line),
    0 1px 2px rgb(0 0 0 / 6%);
}
.mastery-input-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}
.mastery-clear-btn {
  min-height: 28px !important;
  padding: 2px 7px !important;
  border-color: transparent !important;
  background: transparent !important;
  color: var(--muted) !important;
  font-size: var(--text-caption) !important;
}
.mastery-clear-btn:not(:disabled):hover {
  color: var(--danger) !important;
  background: var(--danger-soft) !important;
}
.assessment-kind-select {
  width: 132px;
  min-width: 132px;
}
.assessment-count-input {
  width: 78px;
}
.mastery-num {
  width: 68px;
  min-height: 32px;
  padding: 4px 6px;
  text-align: center;
  font-size: var(--text-ui);
  font-variant-numeric: tabular-nums;
}
.mastery-sticky-bar {
  position: sticky;
  bottom: 14px;
  z-index: 8;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 16px;
  padding: 12px 16px;
  border-radius: var(--radius-panel);
  border: 1px solid var(--soft-line);
  background: color-mix(in srgb, var(--surface-elevated) 94%, transparent);
  backdrop-filter: blur(8px);
  box-shadow: var(--float-shadow);
}
.mastery-sticky-status {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-ui);
  font-weight: 600;
  color: var(--ink);
}
.mastery-sticky-status i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--warning);
}
.ep-fieldset label:has(input:checked) {
  box-shadow: inset 0 0 0 1px var(--accent);
}
.mastery-card:focus-within {
  border-color: var(--soft-line);
}
</style>
