<script setup lang="ts">
import {
  Aim,
  ArrowRight,
  Calendar,
  Check,
  CircleCheck,
  Document,
  Files,
  Lightning,
  Reading,
  Timer,
  VideoPlay,
} from "@element-plus/icons-vue";
import { computed, onMounted, ref, watch } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import { findDraft } from "../features/assessment/answerDrafts";
import { reviewSummary, weakThreshold } from "../features/assessment/review";
import { listMastery } from "../features/assessment/api";
import { demoAttempts, questionsByCourse } from "../features/assessment/demo";
import { listKnowledge, listMaterials } from "../features/materials/data";
import { formatTaskReasons } from "../workspace/jobPresentation";
import { updateTaskProgress } from "../features/plan/api";
import { currentTasks, draft, taskStats, version } from "../features/plan/demo";
import type { components } from "../types/api.generated";
import { daysToExam, useCourses } from "../workspace/courses";
import { useRoute, useRouter } from "vue-router";
import AppSelect from "../components/AppSelect.vue";
import TaskUndoToast from "../components/TaskUndoToast.vue";
import {
  canStudy,
  fragmentRecommendation,
  taskBadgeTone,
  taskLabel,
  taskReading,
  type FragmentDuration,
} from "../workspace/studyLinks";
import { listMaterialNotes } from "../features/materials/data";
import { activeMode, autoSprintActive } from "../workspace/preferences";
import {
  formatRelativeTime,
  getNoteDraftActivity,
  recentReading,
  recentStudyActivities,
} from "../workspace/readingPosition";
import { browserState } from "../workspace/storage";
import { useSession } from "../workspace/session";

type Schema = components["schemas"];
const { courses, selected, select, refresh, loading, error, nearest, now } =
  useCourses();
const { user } = useSession();
const route = useRoute(),
  router = useRouter();

watch(
  [autoSprintActive, () => nearest.value?.id, () => route.query.course],
  ([automatic, id, explicit]) => {
    if (automatic && id && !explicit) select(id);
  },
  { immediate: true },
);
const countdown = computed(() =>
  selected.value?.examAt &&
  Date.parse(selected.value.examAt) > now.value.getTime()
    ? daysToExam(selected.value.examAt, now.value)
    : null,
);
function switchCourse(id: string) {
  void router.replace({ path: route.path, query: { course: id } });
}
const overview = ref<Schema["Overview"] | null>(null);
const overviewLoading = ref(false);
let overviewRequest = 0;
const overviewError = ref("");
const unauthenticated = ref(false);
const review = ref(reviewSummary([], []));
const reviewLoading = ref(false);
const reviewError = ref("");
const courseMaterials = ref<Schema["Material"][]>([]);
const materialsLoading = ref(false);
const materialsError = ref(false);
const coursePoints = ref<Schema["KnowledgePoint"][]>([]);
const savingTask = ref("");
const taskError = ref("");
const taskNotice = ref("");
const undoKey = ref("");
const fragmentMinutes = browserState<FragmentDuration>(
  "ep-fragment-minutes",
  5,
  "localStorage",
);
const fragmentDurations: readonly FragmentDuration[] = [3, 5, 10, 15];
watch(
  () => selected.value?.id,
  async (id, _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    courseMaterials.value = [];
    materialsLoading.value = Boolean(id);
    materialsError.value = false;
    coursePoints.value = [];
    review.value = reviewSummary([], []);
    reviewError.value = "";
    reviewLoading.value = Boolean(id);
    if (!id) return;
    try {
      const [materials, points, mastery] = await Promise.allSettled([
        listMaterials(id),
        listKnowledge(id),
        mockEnabled ? Promise.resolve([]) : listMastery(id),
      ]);
      if (!active) return;
      if (materials.status === "fulfilled")
        courseMaterials.value = materials.value;
      else materialsError.value = true;
      materialsLoading.value = false;
      if (points.status === "fulfilled") coursePoints.value = points.value;
      if (points.status === "rejected" || mastery.status === "rejected") {
        reviewError.value = "暂时无法取得当前课程的知识点测量记录。";
        return;
      }
      review.value = reviewSummary(points.value, mastery.value);
    } finally {
      if (active) reviewLoading.value = false;
    }
  },
  { immediate: true },
);

const dayFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
});
const timeFormat = new Intl.DateTimeFormat("zh-CN", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "Asia/Shanghai",
});
const examFormat = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Asia/Shanghai",
});
const today = computed(
  () => overview.value?.today ?? dayFormat.format(new Date()),
);
const nextExam = computed(() =>
  nearest.value?.examAt
    ? {
        name: nearest.value.name,
        days: daysToExam(nearest.value.examAt, now.value),
      }
    : undefined,
);
const statusLabels: Record<Schema["TaskStatus"], string> = {
  not_started: "待开始",
  in_progress: "进行中",
  completed: "已完成",
};
const decisionText: Record<Schema["DiagnosticDecision"], string> = {
  undecided: "可按需参加",
  deferred: "已暂缓，可继续阅读",
  skipped: "本次已跳过",
  participating: "测评进行中",
  completed: "已完成",
};
const decisionFor = (id: string) =>
  decisionText[
    (mockEnabled ? demoAttempts[id]?.decision : null) ??
      courses.value.find((course) => course.id === id)?.diagnosticDecision ??
      "undecided"
  ];
const planVersion = computed(() =>
  mockEnabled
    ? version.value || null
    : (overview.value?.currentPlan?.versionNumber ?? null),
);
const previewDraft = computed(
  () => mockEnabled && !planVersion.value && Boolean(draft.value),
);
const todayTasks = computed(() => {
  const rows = mockEnabled
    ? (previewDraft.value ? (draft.value ?? []) : currentTasks.value)
        .filter(
          (task) => dayFormat.format(new Date(task.start)) === today.value,
        )
        .map((task) => ({
          reading: undefined,
          key: task.key,
          courseId: task.courseId,
          title: task.title,
          minutes: Math.round(
            (Date.parse(task.end) - Date.parse(task.start)) / 60000,
          ),
          start: task.start,
          required: task.required,
          assessment: task.key.startsWith("diagnostic-"),
          priority:
            courses.value.find((course) => course.id === task.courseId)
              ?.priority ?? 0,
          status: task.done ? ("completed" as const) : ("not_started" as const),
          canComplete: !previewDraft.value && !task.done,
          canUndo: !previewDraft.value && task.done,
          issue: "",
          issueBadge: "",
          issueTone: "" as "" | "warning" | "danger",
        }))
    : (overview.value?.todayTasks ?? []).map((task) => ({
        reading:
          task.status !== "completed" && overview.value?.currentPlan
            ? taskReading(task, overview.value.currentPlan.id)
            : undefined,
        key: task.taskKey,
        courseId: task.courseId,
        title: task.title,
        minutes: task.estimatedMinutes,
        start: task.startAt,
        required: task.required,
        assessment: task.kind === "optional_diagnostic",
        priority: task.priority,
        status: task.status,
        canUndo: task.status === "completed" && !!task.undoCompletion,
        issueBadge: task.executionState === "valid" ? "" : taskLabel(task),
        issueTone:
          task.executionState === "valid" ? ("" as const) : taskBadgeTone(task),
        issue:
          task.executionState === "valid"
            ? ""
            : formatTaskReasons(task.executionReasons),
        canComplete: canStudy(task) && task.status !== "completed",
      }));
  return rows.sort((a, b) =>
    activeMode.value === "sprint"
      ? Number(a.status === "completed") - Number(b.status === "completed") ||
        Number(b.required) - Number(a.required) ||
        b.priority - a.priority ||
        Date.parse(a.start) - Date.parse(b.start)
      : Date.parse(a.start) - Date.parse(b.start),
  );
});
const ready = computed(() => mockEnabled || overview.value !== null);
const requiredToday = computed(() =>
  todayTasks.value.filter((task) => task.required),
);
const completedToday = computed(
  () =>
    requiredToday.value.filter((task) => task.status === "completed").length,
);
const averageScore = computed(() => {
  if (mockEnabled) {
    const scores = courses.value.flatMap(
      (course) => demoAttempts[course.id]?.measuredScore ?? [],
    );
    return scores.length
      ? Math.round(
          scores.reduce((sum, score) => sum + score, 0) / scores.length,
        )
      : null;
  }
  const measured = (overview.value?.progress ?? []).filter(
    (item) => item.meanMeasuredScore !== null,
  );
  const total = measured.reduce(
    (sum, item) => sum + item.measuredKnowledgePointCount,
    0,
  );
  return total
    ? Math.round(
        measured.reduce(
          (sum, item) =>
            sum +
            (item.meanMeasuredScore ?? 0) * item.measuredKnowledgePointCount,
          0,
        ) / total,
      )
    : null;
});
const completedMinutes = computed(() =>
  mockEnabled
    ? Math.round(
        currentTasks.value
          .filter((task) => task.done)
          .reduce(
            (sum, task) =>
              sum + (Date.parse(task.end) - Date.parse(task.start)) / 60000,
            0,
          ),
      )
    : (overview.value?.progress ?? []).reduce(
        (sum, row) => sum + row.completedTaskMinutes,
        0,
      ),
);
const stats = computed(() => [
  {
    title: "今日完成",
    value: ready.value ? completedToday.value : "—",
    unit: ready.value ? `/ ${requiredToday.value.length} 项` : "",
    note: requiredToday.value.length
      ? Math.round((completedToday.value / requiredToday.value.length) * 100) +
        "%"
      : "必做任务",
    tone: "blue",
  },
  {
    title: "已完成任务时长",
    value: ready.value ? completedMinutes.value : "—",
    unit: ready.value ? "分钟" : "",
    note: "按计划估算",
    tone: "slate",
  },
  {
    title: mockEnabled ? "最近测评均分" : "知识点测量均分",
    value: averageScore.value ?? "—",
    unit: averageScore.value === null ? "" : "分",
    note: averageScore.value === null ? "暂无测量" : "当前记录",
    tone: "green",
  },
  {
    title: "最近考试",
    value: nextExam.value?.days ?? (ready.value ? "暂无安排" : "—"),
    unit: nextExam.value ? "天后" : "",
    note: nextExam.value?.name ?? "暂无待考课程",
    tone: "amber",
  },
]);
const progress = computed(() =>
  courses.value.map((course) => {
    const item = overview.value?.progress.find(
      (row) => row.courseId === course.id,
    );
    return {
      id: course.id,
      name: course.name,
      exam: course.examAt
        ? examFormat.format(new Date(course.examAt))
        : "日期待定",
      percent: mockEnabled
        ? taskStats(
            currentTasks.value.filter((task) => task.courseId === course.id),
          ).percent
        : (item?.completionPercent ?? null),
    };
  }),
);
const activeReview = computed(() => {
  if (!mockEnabled) return review.value.weak;
  const id = selected.value?.id;
  if (!id) return [];
  const missed = demoAttempts[id]?.missedQuestionIds ?? [];
  const missedPages = new Set(
    questionsByCourse[id]
      ?.filter((question) => missed.includes(question.id))
      .map((question) => question.page),
  );
  return coursePoints.value.flatMap((point) => {
    const source = point.sources.find(
      (item) => item.valid && missedPages.has(item.page),
    );
    return source
      ? [{ id: point.id, title: point.title, score: null, source }]
      : [];
  });
});
const hasMeasurements = computed(() =>
  mockEnabled
    ? !!selected.value && demoAttempts[selected.value.id]?.measuredScore != null
    : review.value.measuredCount > 0,
);
const reading = computed(
  () =>
    courseMaterials.value.find(
      (item) =>
        item.status === "ready" &&
        selected.value &&
        item.id === recentReading(selected.value.id)?.material,
    ) ?? courseMaterials.value.find((item) => item.status === "ready"),
);
const lastPage = computed(() => {
  const recent = selected.value && recentReading(selected.value.id);
  return recent &&
    recent.material === reading.value?.id &&
    recent.page <= reading.value.pageCount
    ? recent.page
    : null;
});
const pendingQuiz = computed(
  () => !mockEnabled && findDraft(selected.value?.id),
);
const nextTask = computed(() =>
  todayTasks.value.find(
    (t) => t.courseId === selected.value?.id && !t.assessment && t.canComplete,
  ),
);
const taskLink = (key: string) => ({ path: "/plan", query: { task: key } });
const assessmentLink = computed(() =>
  pendingQuiz.value
    ? {
        path: "/assessment",
        query: {
          course: pendingQuiz.value.course,
          assessment: pendingQuiz.value.assessment,
        },
      }
    : { path: "/assessment", query: { course: selected.value?.id } },
);

const firstNote = ref<{ page: number; material: string }>();
watch(
  [reading, activeMode, courseMaterials],
  async ([recent, mode, materials], _, onCleanup) => {
    let live = true;
    onCleanup(() => {
      live = false;
    });
    firstNote.value = undefined;
    if (!recent || mode !== "fragment" || pendingQuiz.value) return;
    const candidates = [
      recent,
      ...materials.filter((m) => m.id !== recent.id && m.status === "ready"),
    ];
    for (const { id: material } of candidates) {
      if (!live) return;
      try {
        let page: number | undefined;
        if (mockEnabled) {
          const keys: string[] = JSON.parse(
            sessionStorage.getItem("ep-study-marks") ?? "[]",
          );
          const key = keys.find((k) => k.startsWith(material + ":"));
          if (key) page = Number(key.split(":").at(-1));
        } else
          page = (await listMaterialNotes(material, undefined, 1)).items[0]
            ?.page;
        if (live && page) {
          firstNote.value = { material, page };
          return;
        }
      } catch {
        return;
      }
    }
  },
  { immediate: true },
);
const cards = computed(() =>
  coursePoints.value.filter((p) => p.included && p.description.trim()),
);
const canTestCourse = computed(() =>
  coursePoints.value.some((p) => p.included && p.eligibleForAssessment),
);
const fragmentPlan = computed(() =>
  fragmentRecommendation(fragmentMinutes.value, {
    hasQuiz: !!pendingQuiz.value,
    hasNotes: !!firstNote.value,
    hasCards: !!cards.value.length,
    canTest: canTestCourse.value,
    hasShortTask: Boolean(nextTask.value && nextTask.value.minutes <= 30),
  }),
);
type ResumeAction = {
  label: string;
  to:
    | string
    | {
        path: string;
        query?: Record<string, string | number | undefined>;
        hash?: string;
      };
  primary?: boolean;
};
const resumeCard = computed<{
  eyebrow: string;
  title: string;
  meta: string;
  urgent: boolean;
  actions: ResumeAction[];
} | null>(() => {
  if (!mockEnabled && !user.value) return null;
  const courseNameOf = (id: string) =>
    courses.value.find((c) => c.id === id)?.name ?? "课程";

  // 1. 进行中的复习任务
  const activeTask = todayTasks.value.find(
    (t) => !t.assessment && t.status === "in_progress" && t.canComplete,
  );
  if (activeTask) {
    return {
      eyebrow: "继续上次学习 · 任务进行中",
      title: `${courseNameOf(activeTask.courseId)} · ${activeTask.title}`,
      meta: `预计 ${activeTask.minutes} 分钟 · ${timeFormat.format(new Date(activeTask.start))}`,
      urgent: true,
      actions: [
        {
          label: "继续任务",
          to: activeTask.reading ?? taskLink(activeTask.key),
          primary: true,
        },
        { label: "查看计划", to: taskLink(activeTask.key) },
      ],
    };
  }

  // 2. 尚未提交的测验草稿
  const anyQuiz =
    pendingQuiz.value ||
    (!mockEnabled
      ? courses.value.map((c) => findDraft(c.id)).find(Boolean)
      : undefined);
  if (anyQuiz) {
    return {
      eyebrow: "继续上次学习 · 测验未提交",
      title: `${courseNameOf(anyQuiz.course)} · 未完成测评`,
      meta: "已保留你的答题草稿，可随时继续作答并交卷",
      urgent: true,
      actions: [
        {
          label: "继续答题",
          to: {
            path: "/assessment",
            query: { course: anyQuiz.course, assessment: anyQuiz.assessment },
          },
          primary: true,
        },
      ],
    };
  }

  // 3. 中断的笔记编辑草稿
  const draftNote = getNoteDraftActivity(undefined, selected.value?.id);
  if (draftNote && courses.value.some((c) => c.id === draftNote.courseId)) {
    return {
      eyebrow: "继续上次学习 · 笔记草稿",
      title: `${courseNameOf(draftNote.courseId)} · ${draftNote.fileName.replace(/\.pdf$/i, "")}`,
      meta: `第 ${draftNote.page} 页 · 编辑于 ${formatRelativeTime(draftNote.at, now.value.getTime())}`,
      urgent: true,
      actions: [
        {
          label: "恢复草稿",
          to: {
            path: "/learning",
            query: {
              course: draftNote.courseId,
              material: draftNote.materialId,
              page: draftNote.page,
              restoreDraft: "1",
            },
          },
          primary: true,
        },
      ],
    };
  }

  // 4. 最近活动（刚完成测验有错题 vs 最近阅读 PDF）
  const validCourseIds = new Set(courses.value.map((c) => c.id));
  const latest = recentStudyActivities().find((item) =>
    validCourseIds.has(item.courseId),
  );
  if (
    latest?.type === "assessment_done" &&
    latest.wrongCount > 0 &&
    now.value.getTime() - latest.at < 24 * 3600 * 1000
  ) {
    return {
      eyebrow: "继续上次学习 · 测验刚完成",
      title: `${courseNameOf(latest.courseId)} · ${latest.wrongCount} 道错题待复盘`,
      meta: `${latest.score !== null ? `得分 ${latest.score} 分 · ` : ""}提交于 ${formatRelativeTime(latest.at, now.value.getTime())}`,
      urgent: true,
      actions: [
        {
          label: "查看错题",
          to: {
            path: "/assessment",
            query: { course: latest.courseId, result: latest.assessmentId },
          },
          primary: true,
        },
        {
          label: "查看薄弱项",
          to: {
            path: "/assessment",
            query: { course: latest.courseId, filter: "weak" },
            hash: "#mastery",
          },
        },
      ],
    };
  }

  if (latest?.type === "reading") {
    const pageInfo = latest.pageCount
      ? `第 ${latest.page} / ${latest.pageCount} 页`
      : `第 ${latest.page} 页`;
    const when = formatRelativeTime(latest.at, now.value.getTime());
    return {
      eyebrow: "继续上次学习",
      title: `${courseNameOf(latest.courseId)} · ${latest.fileName.replace(/\.pdf$/i, "")}`,
      meta: `${pageInfo}${when ? ` · 上次阅读于 ${when}` : ""}`,
      urgent: false,
      actions: [
        {
          label: "继续阅读",
          to: {
            path: "/learning",
            query: {
              course: latest.courseId,
              material: latest.materialId,
              page: latest.page,
            },
          },
          primary: true,
        },
        {
          label: "查看笔记",
          to: {
            path: "/learning",
            query: {
              course: latest.courseId,
              material: latest.materialId,
              page: latest.page,
              mode: "fragment",
              view: "notes",
            },
          },
        },
        {
          label: "切换资料",
          to: { path: "/materials", query: { course: latest.courseId } },
        },
      ],
    };
  }

  // 回退：当前课程已有可阅读位置
  if (selected.value && reading.value && lastPage.value) {
    const pos = recentReading(selected.value.id, reading.value.id);
    const when = formatRelativeTime(pos?.at, now.value.getTime());
    return {
      eyebrow: "继续上次学习",
      title: `${selected.value.name} · ${reading.value.fileName.replace(/\.pdf$/i, "")}`,
      meta: `第 ${lastPage.value} / ${reading.value.pageCount} 页${when ? ` · 上次阅读于 ${when}` : ""}`,
      urgent: false,
      actions: [
        {
          label: "继续阅读",
          to: {
            path: "/learning",
            query: {
              course: selected.value.id,
              material: reading.value.id,
              page: lastPage.value,
            },
          },
          primary: true,
        },
        {
          label: "查看笔记",
          to: {
            path: "/learning",
            query: {
              course: selected.value.id,
              material: reading.value.id,
              page: lastPage.value,
              mode: "fragment",
              view: "notes",
            },
          },
        },
        {
          label: "切换资料",
          to: { path: "/materials", query: { course: selected.value.id } },
        },
      ],
    };
  }
  return null;
});
const modeCopy = computed(
  () =>
    ({
      focus: {
        icon: Reading,
        label: "专注学习 · 连续阅读",
        title: reading.value
          ? reading.value.fileName.replace(/\.pdf$/i, "") +
            (lastPage.value ? " · 第 " + lastPage.value + " 页" : "")
          : "从课程正文开始",
        action: lastPage.value ? "继续上次阅读" : "开始阅读",
      },
      fragment: {
        icon: Lightning,
        label: "碎片学习 · 短时回顾",
        title: fragmentPlan.value.title,
        action: fragmentPlan.value.action,
      },
      sprint: {
        icon: Timer,
        label: "冲刺学习 · 考前重点",
        title: activeReview.value[0]
          ? "复习薄弱点 · " + activeReview.value[0].title
          : nextTask.value
            ? "下一项：" + nextTask.value.title
            : "查看接下来的复习安排",
        action: activeReview.value[0]
          ? activeReview.value[0].source
            ? "打开来源页"
            : "查看测评"
          : nextTask.value
            ? nextTask.value.reading
              ? "开始复习"
              : "查看任务"
            : "查看复习计划",
      },
    })[activeMode.value],
);
const reviewLink = (point: { source?: Schema["SourceRef"] }) =>
  point.source
    ? {
        path: "/learning",
        query: {
          course: selected.value?.id,
          material: point.source.materialId,
          page: point.source.page,
          mode: "sprint",
          ...(!mockEnabled && point.source.chunkId
            ? { chunk: point.source.chunkId }
            : {}),
        },
      }
    : assessmentLink.value;
const modeLink = computed(() => {
  const course = selected.value;
  if (!mockEnabled && !user.value) return { label: "登录后开始", to: "/auth" };
  if (!course) return { label: "添加首门课程", to: "/courses?create=1" };
  const material = reading.value;
  const materialsPath = { path: "/materials", query: { course: course.id } };
  if (activeMode.value === "fragment" && pendingQuiz.value)
    return { label: "继续测验", to: assessmentLink.value };
  if (!material) {
    if (materialsLoading.value || materialsError.value)
      return { label: "查看课程资料", to: materialsPath };
    if (
      courseMaterials.value.some((item) =>
        ["pending", "processing"].includes(item.status),
      )
    )
      return { label: "查看资料处理进度", to: materialsPath };
    if (courseMaterials.value.length)
      return { label: "检查资料状态", to: materialsPath };
    return {
      label: "上传课程资料",
      to: { ...materialsPath, hash: "#upload-material" },
    };
  }
  const decision = mockEnabled
    ? (demoAttempts[course.id]?.decision ?? course.diagnosticDecision)
    : course.diagnosticDecision;
  if (!mockEnabled && decision === "undecided")
    return {
      label: "选择是否诊断",
      to: { path: "/assessment", query: { course: course.id } },
    };
  if (activeMode.value === "fragment") {
    const plan = fragmentPlan.value;
    if (plan.kind === "test") {
      return {
        label: plan.action,
        to: {
          path: "/assessment",
          query: {
            course: course.id,
            minutes: String(plan.quizMinutes ?? fragmentMinutes.value),
          },
        },
      };
    }
    if (plan.kind === "task" && nextTask.value) {
      return {
        label: plan.action,
        to: nextTask.value.reading ?? taskLink(nextTask.value.key),
      };
    }
    if (plan.kind === "prepare")
      return { label: plan.action, to: materialsPath };
    return {
      label: plan.action,
      to: {
        path: "/learning",
        query: {
          course: course.id,
          material:
            plan.kind === "notes"
              ? (firstNote.value?.material ?? material.id)
              : material.id,
          mode: "fragment",
          view: plan.kind === "cards" ? "cards" : "notes",
          page: plan.kind === "notes" ? firstNote.value?.page : undefined,
        },
      },
    };
  }
  if (activeMode.value === "sprint") {
    return {
      label: modeCopy.value.action,
      to: activeReview.value[0]
        ? reviewLink(activeReview.value[0])
        : nextTask.value
          ? (nextTask.value.reading ?? taskLink(nextTask.value.key))
          : "/plan",
    };
  }
  return {
    label: modeCopy.value.action,
    to: {
      path: "/learning",
      query: { mode: activeMode.value, course: course.id },
    },
  };
});
const canShowSecondaryAssessment = computed(
  () =>
    modeLink.value.to !== assessmentLink.value &&
    Boolean(
      pendingQuiz.value ||
        (activeMode.value !== "focus" &&
          reading.value &&
          modeLink.value.label !== "选择是否诊断" &&
          (mockEnabled ||
            coursePoints.value.some(
              (p) => p.included && p.eligibleForAssessment,
            ))),
    ),
);
const heroCard = computed<{
  eyebrow: string;
  modeBadge: string;
  title: string;
  meta: string;
  urgent: boolean;
  primaryAction: ResumeAction;
  secondaryActions: ResumeAction[];
} | null>(() => {
  const resume = resumeCard.value;
  const course = selected.value;
  if (!resume && !course) return null;

  if (resume?.urgent) {
    const primaryAction = resume.actions[0] ?? {
      label: modeLink.value.label,
      to: modeLink.value.to,
      primary: true,
    };
    const secondaryActions = [...resume.actions.slice(1)];
    if (
      course &&
      activeMode.value !== "focus" &&
      modeLink.value.label !== primaryAction.label &&
      !secondaryActions.some((item) => item.label === modeLink.value.label)
    ) {
      secondaryActions.push({
        label: modeLink.value.label,
        to: modeLink.value.to,
      });
    }
    return {
      eyebrow: resume.eyebrow,
      modeBadge: course ? modeCopy.value.label : "",
      title: resume.title,
      meta: resume.meta,
      urgent: true,
      primaryAction,
      secondaryActions,
    };
  }

  if (!course) return null;

  const canRead = Boolean(
    reading.value && modeLink.value.label !== "选择是否诊断",
  );
  if (activeMode.value === "focus" && resume && canRead) {
    return {
      eyebrow: `${course.name} · ${modeCopy.value.label}`,
      modeBadge: "",
      title: resume.title,
      meta: resume.meta,
      urgent: false,
      primaryAction: resume.actions[0] ?? {
        label: modeLink.value.label,
        to: modeLink.value.to,
        primary: true,
      },
      secondaryActions: resume.actions.slice(1),
    };
  }

  const primaryAction: ResumeAction = {
    label: modeLink.value.label,
    to: modeLink.value.to,
    primary: true,
  };
  const secondaryActions: ResumeAction[] = [];
  if (canShowSecondaryAssessment.value) {
    secondaryActions.push({
      label: pendingQuiz.value
        ? "继续未完成测验"
        : activeMode.value === "fragment"
          ? "快速测验"
          : "按需诊断",
      to: assessmentLink.value,
    });
  }
  if (
    resume &&
    activeMode.value !== "focus" &&
    resume.actions[0] &&
    resume.actions[0].label !== primaryAction.label &&
    !secondaryActions.some((item) => item.label === resume.actions[0]?.label)
  ) {
    secondaryActions.push({
      label: resume.actions[0].label,
      to: resume.actions[0].to,
    });
  }
  return {
    eyebrow: `${course.name} · ${modeCopy.value.label}`,
    modeBadge: "",
    title: canRead ? modeCopy.value.title : course.name,
    meta: "",
    urgent: false,
    primaryAction,
    secondaryActions,
  };
});
const activeJobs = computed(() => overview.value?.jobs ?? []);
const steps = computed(() => [
  {
    label: "资料解析",
    icon: Document,
    path: "/materials",
    note: activeJobs.value.some(
      (job) =>
        job.kind === "material_processing" &&
        (selected.value ? job.courseIds.includes(selected.value.id) : true),
    )
      ? "处理中"
      : reading.value
        ? "已有资料可阅读"
        : "上传并处理课程资料",
  },
  {
    label: "知识审核",
    icon: Check,
    path: "/materials#knowledge-review",
    note: coursePoints.value.length
      ? `共 ${coursePoints.value.filter((point) => point.included).length} 项知识点`
      : "核对知识范围与来源",
  },
  {
    label: "诊断测评",
    icon: Aim,
    path: "/assessment",
    note: selected.value ? decisionFor(selected.value.id) : "可按需参加",
  },
  {
    label: "计划生成",
    icon: Calendar,
    path: "/plan",
    note: planVersion.value
      ? `已发布 V${planVersion.value}`
      : previewDraft.value
        ? "等待确认"
        : "查看草案与排程",
  },
]);

async function loadOverview() {
  if (mockEnabled || overviewLoading.value) return;
  const request = ++overviewRequest;
  overviewLoading.value = true;
  overviewError.value = "";
  unauthenticated.value = false;
  try {
    const next = await apiClient.get<Schema["Overview"]>("/overview");
    if (request === overviewRequest) overview.value = next;
  } catch (cause) {
    if (request !== overviewRequest) return;
    if (cause instanceof ApiError && cause.status === 401) {
      unauthenticated.value = true;
      overview.value = null;
    } else
      overviewError.value =
        cause instanceof Error ? cause.message : "学习概览暂不可用。";
  } finally {
    if (request === overviewRequest) overviewLoading.value = false;
  }
}
async function toggleTask(key: string) {
  if (savingTask.value || overviewLoading.value) return;
  taskError.value = "";
  taskNotice.value = "";
  if (mockEnabled) {
    const task = currentTasks.value.find((item) => item.key === key);
    if (task && !previewDraft.value) task.done = !task.done;
    return;
  }
  const task = overview.value?.todayTasks.find((item) => item.taskKey === key);
  const plan = overview.value?.currentPlan;
  if (!task || !plan) return;
  const undo = task.status === "completed";
  const target = undo ? task.undoCompletion?.status : "completed";
  if (!target) return;
  savingTask.value = key;
  try {
    const result = await updateTaskProgress(
      plan.id,
      task,
      target,
      crypto.randomUUID(),
    );
    if (overview.value?.currentPlan?.id !== plan.id) return;
    overview.value.todayTasks = overview.value.todayTasks.map((row) =>
      row.taskKey === key ? result.task : row,
    );
    undoKey.value = undo ? "" : key;
    taskNotice.value = undo
      ? result.task.status === "in_progress"
        ? `已撤销完成，恢复为进行中（剩余 ${result.task.remainingMinutes} 分钟）`
        : "已撤销完成，任务已恢复为待开始"
      : `已完成「${task.title}」`;
    await loadOverview();
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "VERSION_CONFLICT")
      await loadOverview();
    taskError.value =
      cause instanceof Error ? cause.message : "无法更新任务进度。";
  } finally {
    savingTask.value = "";
  }
}
function reloadAll() {
  void refresh();
  void loadOverview();
}
watch(
  () => user.value?.id,
  (nextId) => {
    if (mockEnabled) return;
    overviewRequest++;
    overviewLoading.value = false;
    overview.value = null;
    if (!nextId) {
      overviewError.value = "";
      taskError.value = "";
      taskNotice.value = "";
      unauthenticated.value = true;
      return;
    }
    reloadAll();
  },
);
onMounted(reloadAll);
</script>

<template>
  <section aria-labelledby="workspace-title" class="home">
    <header class="ep-page-head home-head">
      <div>
        <h1 id="workspace-title">学习概览</h1>
        <small v-if="mockEnabled">{{ today }} · 演示日期</small>
      </div>
      <div class="ep-actions">
        <label v-if="selected" class="ep-course-select"
          >当前课程<AppSelect
            aria-label="当前课程"
            :model-value="selected.id"
            :options="courses.map((c) => ({ value: c.id, label: c.name }))"
            @change="switchCourse(String($event))"
        /></label>
        <RouterLink
          v-if="!selected"
          class="ep-button primary home-primary"
          :to="modeLink.to"
          >{{ modeLink.label }}</RouterLink
        >
      </div>
    </header>
    <p v-if="loading || overviewLoading" role="status">正在加载学习概览…</p>
    <div
      v-else-if="unauthenticated"
      class="ep-banner ep-card-head"
      role="status"
    >
      <span>请先登录</span>
      <RouterLink class="ep-button ep-btn-sm primary" to="/auth"
        >登录 / 注册</RouterLink
      >
    </div>
    <p v-else-if="error || overviewError" class="ep-error" role="alert">
      {{ overviewError || error }}
      <button type="button" @click="reloadAll">重试</button>
    </p>
    <p v-if="taskError" class="ep-error" role="alert">
      {{ taskError }}
      <button type="button" @click="loadOverview">刷新任务</button>
    </p>
    <TaskUndoToast
      :message="taskNotice"
      :can-undo="todayTasks.some((t) => t.canUndo && t.key === undoKey)"
      :busy="Boolean(savingTask)"
      @undo="toggleTask(undoKey)"
      @dismiss="
        taskNotice = '';
        undoKey = '';
      "
    />

    <article
      v-if="heroCard"
      class="home-mode ep-card-glow"
      :data-mode="activeMode"
      :data-urgent="heroCard.urgent || undefined"
    >
      <span class="ep-metric-icon"
        ><component :is="modeCopy.icon" aria-hidden="true"
      /></span>
      <div class="home-mode-body">
        <div class="home-mode-eyebrow">
          <span class="eyebrow">{{ heroCard.eyebrow }}</span>
          <span v-if="heroCard.modeBadge" class="ep-badge">{{
            heroCard.modeBadge
          }}</span>
        </div>
        <h2>{{ heroCard.title }}</h2>
        <p v-if="heroCard.meta" class="home-mode-meta">{{ heroCard.meta }}</p>
        <div
          v-if="selected && activeMode === 'fragment'"
          class="fragment-duration-row"
          role="group"
          aria-label="现在有多少时间"
        >
          <span class="fragment-prompt">现在有多少时间？</span>
          <button
            v-for="mins in fragmentDurations"
            :key="mins"
            type="button"
            class="ep-btn-sm fragment-pill"
            :aria-pressed="fragmentMinutes === mins"
            @click="fragmentMinutes = mins"
          >
            {{ mins }} 分钟
          </button>
          <small class="ep-muted fragment-sub">{{
            fragmentPlan.subtitle
          }}</small>
        </div>
        <p
          v-else-if="selected && activeMode === 'sprint'"
          class="home-mode-meta"
        >
          <template v-if="countdown !== null">
            {{ countdown === 0 ? "今天考试" : `距考试 ${countdown} 天` }} ·
          </template>
          剩余薄弱项 {{ activeReview.length }} 项 · 今日待完成必做
          {{ requiredToday.length - completedToday }} 项
        </p>
      </div>
      <div class="home-mode-links">
        <RouterLink
          class="ep-button primary home-primary"
          :to="heroCard.primaryAction.to"
          ><VideoPlay class="ep-icon" aria-hidden="true" />{{
            heroCard.primaryAction.label
          }}</RouterLink
        >
        <RouterLink
          v-for="act in heroCard.secondaryActions"
          :key="act.label"
          class="ep-button ep-btn-sm"
          :to="act.to"
          >{{ act.label }}</RouterLink
        >
      </div>
    </article>

    <div class="ep-stat-grid home-stats" aria-label="学习统计">
      <article
        v-for="item in stats"
        :key="item.title"
        class="ep-card home-stat"
        :data-tone="item.tone"
      >
        <div>
          <span class="ep-stat-label">{{ item.title }}</span>
          <div class="ep-stat-value">
            {{ item.value }} <small v-if="item.unit">{{ item.unit }}</small>
          </div>
        </div>
        <span class="home-stat-note">{{ item.note }}</span>
      </article>
    </div>

    <div class="home-grid home-upper">
      <article class="ep-card home-panel">
        <header class="ep-card-head">
          <h2>今日复习计划</h2>
          <RouterLink class="ep-button ep-btn-sm" to="/plan"
            >查看日历 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </header>
        <div v-if="!todayTasks.length" class="ep-empty home-empty-plan">
          <p>
            {{
              !ready
                ? "等待数据"
                : planVersion
                  ? "今日无安排，可前往日历查看后续复习任务"
                  : "尚未发布复习计划，生成并确认后今日任务将显示在这里"
            }}
          </p>
          <RouterLink
            v-if="ready && !planVersion"
            class="ep-button ep-btn-sm tone-teal"
            to="/plan"
            >前往生成复习计划 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </div>
        <ul v-else class="ep-list home-task-list ep-scroll-list">
          <li
            v-for="task in todayTasks"
            :key="task.key"
            class="home-task"
            :data-done="task.status === 'completed'"
            :data-optional="!task.required"
          >
            <RouterLink
              v-if="task.assessment"
              class="ep-button home-check"
              :to="{ path: '/assessment', query: { course: task.courseId } }"
              aria-label="按需参加诊断"
              ><Aim class="ep-icon" aria-hidden="true"
            /></RouterLink>
            <button
              v-else
              class="home-check"
              type="button"
              role="checkbox"
              :aria-checked="task.status === 'completed'"
              :aria-label="task.title"
              :title="
                task.issue ||
                (task.canUndo
                  ? '取消勾选，恢复之前的进度'
                  : task.status === 'completed'
                    ? '历史完成记录，只读'
                    : previewDraft
                      ? '草案待确认'
                      : '标为已完成')
              "
              :disabled="
                (!task.canComplete && !task.canUndo) ||
                Boolean(savingTask) ||
                overviewLoading
              "
              @click="toggleTask(task.key)"
            >
              <Check
                v-if="task.status === 'completed'"
                class="ep-icon"
                aria-hidden="true"
              />
            </button>
            <div class="home-task-info">
              <small>{{
                courses.find((course) => course.id === task.courseId)?.name ??
                "课程"
              }}</small
              ><strong>{{ task.title }}</strong
              ><small
                >{{
                  task.assessment
                    ? decisionFor(task.courseId)
                    : previewDraft
                      ? "草案待确认"
                      : statusLabels[task.status]
                }}
                · {{ task.minutes }} 分钟</small
              >
              <small v-if="task.issueBadge" class="home-task-issue">
                <span class="ep-badge" :data-tone="task.issueTone">{{
                  task.issueBadge
                }}</span>
                <span>{{ task.issue }}</span>
              </small>
            </div>
            <time :datetime="task.start"
              ><Timer class="ep-icon" aria-hidden="true" />{{
                timeFormat.format(new Date(task.start))
              }}</time
            >
            <RouterLink
              class="ep-button ep-btn-sm"
              :to="
                task.assessment
                  ? { path: '/assessment', query: { course: task.courseId } }
                  : (task.reading ?? taskLink(task.key))
              "
              :aria-label="'查看 ' + task.title"
              >{{
                task.assessment
                  ? "按需测验"
                  : task.reading
                    ? task.status === "in_progress"
                      ? "继续复习"
                      : "开始复习"
                    : "查看任务"
              }}</RouterLink
            >
          </li>
        </ul>
      </article>
      <article class="ep-card home-panel">
        <header class="ep-card-head">
          <h2>课程进度</h2>
          <RouterLink class="ep-button ep-btn-sm" to="/courses"
            >管理课程 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </header>
        <p v-if="!progress.length" class="ep-empty">暂无课程</p>
        <ul v-else class="ep-list home-course-list ep-scroll-list">
          <li v-for="course in progress" :key="course.id">
            <div>
              <div class="ep-card-head">
                <strong>{{ course.name }}</strong
                ><small>考试 · {{ course.exam }}</small>
              </div>
              <progress
                v-if="course.percent !== null"
                class="ep-meter"
                :aria-label="course.name + '必做任务完成率'"
                :value="course.percent"
                max="100"
              />
            </div>
            <strong>{{
              course.percent === null ? "—" : course.percent + "%"
            }}</strong>
          </li>
        </ul>
      </article>
    </div>
    <div class="home-grid home-lower">
      <article class="ep-card home-panel">
        <header class="ep-card-head">
          <h2>
            需要加强<span v-if="selected" class="ep-muted">
              · {{ selected.name }}</span
            >
          </h2>
          <RouterLink
            class="ep-button ep-btn-sm tone-amber"
            :to="assessmentLink"
            >查看测评 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </header>
        <p v-if="reviewLoading" class="workflow-copy" role="status">
          正在查看测量记录…
        </p>
        <p v-else-if="reviewError" class="ep-empty" role="alert">
          {{ reviewError }}
        </p>
        <p v-else-if="!selected" class="ep-empty">选择课程后查看薄弱知识点</p>
        <div
          v-else-if="!activeReview.length"
          class="review-result"
          role="status"
        >
          <template v-if="hasMeasurements && !mockEnabled">
            <strong
              ><CircleCheck
                class="ep-icon"
                aria-hidden="true"
              />已测知识点均已达标</strong
            >
            <p>仅显示低于 {{ weakThreshold }} 分的知识点。</p>
          </template>
          <p v-else-if="hasMeasurements">暂无待复习的错题来源</p>
          <template v-else>
            <strong>尚未测评</strong>
            <p>完成测评后，这里会显示需要加强的知识点。</p>
            <RouterLink class="ep-button ep-btn-sm" :to="assessmentLink">{{
              pendingQuiz ? "继续测验" : "去测评"
            }}</RouterLink>
          </template>
        </div>
        <ul v-else class="ep-list home-review ep-scroll-list">
          <li v-for="point in activeReview" :key="point.id">
            <div class="ep-card-head">
              <RouterLink
                class="ep-button ep-btn-sm tone-teal"
                :to="reviewLink(point)"
                >{{ point.title }}</RouterLink
              ><strong v-if="point.score !== null">{{ point.score }} 分</strong
              ><span v-else class="ep-badge">错题来源</span>
            </div>
            <progress
              class="ep-meter"
              :aria-label="point.title + '测量得分'"
              v-if="point.score !== null"
              :value="point.score"
              max="100"
            />
          </li>
        </ul>
      </article>
      <details
        class="ep-card home-panel home-workflow"
        :open="
          !planVersion ||
          !!activeJobs.length ||
          !!materialsError ||
          !!previewDraft
        "
      >
        <summary class="ep-card-head">
          <strong>学习流程</strong>
          <span
            class="ep-badge home-live-badge"
            :data-state="planVersion || previewDraft ? 'ready' : undefined"
            ><i v-if="planVersion || previewDraft" aria-hidden="true"></i
            >{{
              planVersion
                ? "计划已发布"
                : previewDraft
                  ? "等待确认"
                  : "备考准备"
            }}</span
          >
        </summary>
        <ol class="ep-list home-pipeline">
          <li v-for="step in steps" :key="step.label">
            <RouterLink :to="step.path"
              ><span class="ep-metric-icon"
                ><component :is="step.icon" aria-hidden="true" /></span
              ><span
                ><strong>{{ step.label }}</strong
                ><small>{{ step.note }}</small></span
              ></RouterLink
            >
          </li>
        </ol>
        <p v-if="activeJobs.length" class="workflow-note">
          <Files class="ep-icon" aria-hidden="true" /><span
            >后台有 {{ activeJobs.length }} 项任务处理中</span
          >
        </p>
      </details>
    </div>
  </section>
</template>

<style scoped>
.home-head {
  margin-bottom: 18px;
}
.home-head h1 {
  margin: 0;
}
.home .home-primary {
  min-height: 41px;
  padding-inline: 15px;
}
.home-mode {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 16px;
  padding: 18px var(--space-6);
  border-radius: var(--radius-panel);
}
.home-mode.ep-card-glow {
  --glow-surface: var(--soft);
}
.home-mode[data-urgent="true"] {
  --glow-surface: var(--surface);
}
.home-mode-eyebrow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.home-mode .ep-metric-icon {
  width: 44px;
  height: 44px;
}
.home-mode .ep-metric-icon svg {
  width: 23px;
  height: 23px;
}
.home-mode h2 {
  font-size: var(--text-heading);
  margin: 2px 0 0;
  overflow-wrap: anywhere;
}
.home-mode p,
.home-mode-meta {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: var(--text-caption);
}
.home-mode-links {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.home-workflow {
  align-self: start;
}
.home-workflow summary {
  cursor: pointer;
  padding: var(--space-5);
  font-size: var(--text-heading);
}
.home-workflow summary::after {
  content: "展开";
  color: var(--accent);
  font-size: var(--text-ui);
}
.home-workflow[open] summary::after {
  content: "收起";
}
.home-workflow summary .ep-badge {
  margin-right: auto;
}

.home-mode-links a,
.home-panel header > a {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  text-decoration: none;
}
.home-stats {
  margin: 18px 0;
}
.home-stat {
  display: flex;
  align-items: end;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  padding: 18px 20px;
}
.home-stat .ep-stat-label {
  margin: 0 0 10px;
  color: var(--ink);
  font-size: var(--text-ui);
}
.home-stat .ep-stat-value small {
  font-size: 0.76em;
  color: inherit;
}
.home-stat-note {
  align-self: end;
  margin-inline-start: auto;
  color: var(--muted);
  font-size: var(--text-caption);
  font-weight: 600;
  text-align: end;
  overflow-wrap: anywhere;
  min-width: 0;
}
.home-stat[data-tone="green"] .home-stat-note {
  color: var(--positive);
}
.home-live-badge i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.home-grid {
  display: grid;
  gap: 18px;
  margin-top: 20px;
}
.home-upper {
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
}
.home-lower {
  grid-template-columns: minmax(0, 1fr);
}
.review-result {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 18px;
  padding: 0 21px 20px;
}
.review-result strong + p {
  border-left: 1px solid var(--line);
  padding-left: 18px;
}
.review-result strong {
  display: flex;
  align-items: center;
  gap: 8px;
}
.review-result .ep-icon {
  color: var(--positive);
  width: 24px;
  height: 24px;
}
.review-result p {
  color: var(--muted);
  margin: 0;
  line-height: 1.6;
}
.home-grid > .home-panel {
  padding: 0;
  overflow: hidden;
  margin: 0;
}
.home-panel header {
  min-height: 62px;
  padding: 16px 21px;
}
.home-panel .ep-empty {
  display: grid;
  align-content: center;
  justify-items: center;
  gap: 10px;
  min-height: 108px;
  margin: 0 18px 18px;
}
.home-empty-plan p {
  margin: 0;
}
.home-empty-plan .ep-button {
  margin-inline-start: 0;
}
.home-task-list {
  gap: 0;
  margin: 0;
}
.home-task {
  min-height: 84px;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 13px;
  padding: 12px 21px;
  border-top: 1px solid var(--line-soft);
}
.home-task[data-done="true"] {
  background: var(--surface-alt);
}
.home-task[data-done="true"] .home-task-info strong {
  text-decoration: line-through;
  color: var(--muted);
}
.home-task .home-check {
  min-height: 22px;
  width: 22px;
  border-radius: var(--radius-control);
  padding: 0;
}
.home-task[data-done="true"] .home-check {
  background: var(--accent-fill);
  color: #ffffff;
  border-color: transparent;
  opacity: 1;
}
.home-task[data-done="true"] .home-check:enabled:hover {
  background: var(--surface);
  color: var(--accent);
  border-color: var(--accent);
}
.home-task[data-optional="true"] .home-check {
  background: var(--soft);
  color: var(--accent);
}
.home-task-info {
  display: grid;
  gap: 2px;
  min-width: 0;

  overflow-wrap: anywhere;
}
.home-task-info small,
.home-task time,
.home-course-list small {
  color: var(--muted);
  font-size: var(--text-caption);
}
.home-task time {
  display: flex;
  align-items: center;
  gap: 5px;
  font-variant-numeric: tabular-nums;
}
.workflow-copy {
  margin: 0 21px 10px;
  font-size: var(--text-caption);
}
.home-pipeline {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0 16px 16px;
  gap: 0;
}
.home-pipeline li {
  position: relative;
}
.home-pipeline li:not(:last-child)::after {
  content: "";
  position: absolute;
  left: calc(50% + 32px);
  right: calc(-50% + 32px);
  top: 26px;
  border-top: 2px solid var(--line);
  pointer-events: none;
}
.home-pipeline .ep-metric-icon {
  width: 36px;
  height: 36px;
  background: transparent;
  color: var(--ink);
  border: none;
}
.home-pipeline .ep-metric-icon svg {
  width: 28px;
  height: 28px;
}
.home-pipeline a {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 6px;
  color: var(--ink);
  text-decoration: none;
  border-radius: var(--radius-control);
  padding: 8px;
  overflow-wrap: anywhere;
}
.home-pipeline a:hover {
  background: var(--surface-alt);
}
.home-pipeline small {
  display: block;
  color: var(--muted);
  font-size: var(--text-caption);
}
.workflow-note {
  display: flex;
  gap: 9px;
  align-items: center;
  margin: 14px 21px 18px;
  padding: 11px 13px;
  background: var(--surface-alt);
  border: 1px solid var(--line-soft);
  color: var(--muted);
  border-radius: var(--radius-control);
  font-size: var(--text-caption);
}
.home-course-list,
.home-review {
  margin: 0 21px 20px;
  gap: var(--space-4);
}
.home-course-list li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
}
.home-course-list .ep-meter {
  height: 10px;
  margin-top: 8px;
}
.home-course-list .ep-card-head strong {
  overflow-wrap: anywhere;
}
.home-course-list li .ep-meter::-webkit-progress-value {
  background: var(--accent-fill);
}
.home-course-list li > strong:last-child {
  text-align: right;
  font-size: var(--text-caption);
  font-variant-numeric: tabular-nums;
}
.home-review .ep-meter::-webkit-progress-value {
  background: #c88932;
}
.home-review strong {
  color: var(--warning);
  font-size: var(--text-caption);
}
.home-review a {
  font-weight: 650;
  text-decoration: none;
}
@media (max-width: 1180px) {
  .home-stat-note {
    font-weight: 500;
  }
}
@media (max-width: 900px) {
  .home-upper {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 560px) {
  .home-mode {
    grid-template-columns: auto minmax(0, 1fr);
  }
  .home-mode-links {
    grid-column: 2;
    justify-items: start;
  }
  .home-task {
    padding-inline: 12px;
    gap: 7px;
  }
}
@media (max-width: 680px) {
  .home-stat {
    padding: 14px;
    display: grid;
  }
  .home-stat-note {
    margin: 0;
    text-align: left;
  }
  .home-pipeline {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    margin-inline: 6px;
  }
  .home-pipeline li::after {
    display: none;
  }
  .review-result strong + p {
    padding: 0;
    border: 0;
  }
  .home-mode {
    padding: 14px;
    gap: 10px;
  }
  .home-workflow summary {
    padding: 16px;
    flex-wrap: wrap;
  }
}
.home-mode-body {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.fragment-duration-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
}
.fragment-prompt {
  font-size: var(--text-caption);
  font-weight: 600;
  color: var(--muted);
  margin-right: 2px;
}
.fragment-pill {
  min-height: 26px;
  padding: 2px 10px;
  font-size: var(--text-caption);
}
.fragment-pill[aria-pressed="true"] {
  background: var(--soft);
  color: var(--accent);
  border-color: var(--soft-line);
  font-weight: 650;
}
.fragment-sub {
  width: 100%;
  font-size: var(--text-caption);
}
.home-task-issue {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
}
.home-task-issue .ep-badge[data-tone="warning"] {
  background: var(--warning-soft);
  color: var(--warning);
  border-color: color-mix(in srgb, var(--warning) 35%, transparent);
}
.home-task-issue .ep-badge[data-tone="danger"] {
  background: var(--danger-soft);
  color: var(--danger);
  border-color: color-mix(in srgb, var(--danger) 35%, transparent);
}
</style>
