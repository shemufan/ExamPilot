<script setup lang="ts">
import {
  Aim,
  ArrowRight,
  Calendar,
  Check,
  DataAnalysis,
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
import { listMastery } from "../features/assessment/api";
import { demoAttempts, questionsByCourse } from "../features/assessment/demo";
import { listKnowledge, listMaterials } from "../features/materials/data";
import { updateTaskProgress } from "../features/plan/api";
import { currentTasks, draft, taskStats, version } from "../features/plan/demo";
import type { components } from "../types/api.generated";
import { daysToExam, useCourses } from "../workspace/courses";
import { activeMode } from "../workspace/preferences";
import { recentReading } from "../workspace/readingPosition";
import { useSession } from "../workspace/session";

type Schema = components["schemas"];
const { courses, selected, select, refresh, loading, error } = useCourses();
const { user } = useSession();
const overview = ref<Schema["Overview"] | null>(null);
const overviewLoading = ref(false);
let overviewRequest = 0;
const overviewError = ref("");
const unauthenticated = ref(false);
const reviewPoints = ref<
  { id: string; title: string; score: number; source?: Schema["SourceRef"] }[]
>([]);
const reviewLoading = ref(false);
const reviewError = ref("");
const courseMaterials = ref<Schema["Material"][]>([]);
const materialsLoading = ref(false);
const materialsError = ref(false);
const coursePoints = ref<Schema["KnowledgePoint"][]>([]);
const savingTask = ref("");
const taskError = ref("");
const taskNotice = ref("");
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
    reviewPoints.value = [];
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
      const byId = new Map(
        points.value
          .filter((point) => point.included)
          .map((point) => [point.id, point]),
      );
      reviewPoints.value = mastery.value
        .flatMap((item) => {
          const point = byId.get(item.knowledgePointId);
          return point && item.measuredScore !== null
            ? [
                {
                  id: point.id,
                  title: point.title,
                  score: item.measuredScore,
                  source: point.sources.find((source) => source.valid),
                },
              ]
            : [];
        })
        .sort((a, b) => a.score - b.score)
        .slice(0, 3);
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
const greeting = computed(() => {
  const hour = Number(timeFormat.format(new Date()).split(":")[0]);
  return hour < 11
    ? "早上好"
    : hour < 14
      ? "中午好"
      : hour < 18
        ? "下午好"
        : "晚上好";
});
const nextExam = computed(
  () =>
    courses.value
      .flatMap((course) =>
        course.examAt
          ? [{ name: course.name, days: daysToExam(course.examAt) }]
          : [],
      )
      .filter((item) => item.days >= 0)
      .sort((a, b) => a.days - b.days)[0],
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
        }))
    : (overview.value?.todayTasks ?? []).map((task) => ({
        key: task.taskKey,
        courseId: task.courseId,
        title: task.title,
        minutes: task.estimatedMinutes,
        start: task.startAt,
        required: task.required,
        assessment: task.kind === "optional_diagnostic",
        priority: task.priority,
        status: task.status,
        canComplete:
          task.executionState === "valid" && task.status !== "completed",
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
    icon: Aim,
    tone: "blue",
  },
  {
    title: "已完成任务时长",
    value: ready.value ? (completedMinutes.value / 60).toFixed(1) : "—",
    unit: ready.value ? "小时" : "",
    note: "按计划估算",
    icon: Timer,
    tone: "slate",
  },
  {
    title: mockEnabled ? "最近测评均分" : "知识点测量均分",
    value: averageScore.value ?? "—",
    unit: averageScore.value === null ? "" : "分",
    note: averageScore.value === null ? "暂无测量" : "当前记录",
    icon: DataAnalysis,
    tone: "green",
  },
  {
    title: "最近考试",
    value: nextExam.value?.days ?? "—",
    unit: nextExam.value ? "天后" : "",
    note: nextExam.value?.name ?? "暂无待考课程",
    icon: Calendar,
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
  if (!mockEnabled) return reviewPoints.value;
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
  todayTasks.value.find((t) => !t.assessment && t.canComplete),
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
    : "/assessment",
);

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
        title: "快速回顾重点笔记",
        action: "查看重点笔记",
      },
      sprint: {
        icon: Timer,
        label: "冲刺学习 · 考前重点",
        title: activeReview.value[0]
          ? "复习薄弱点 · " + activeReview.value[0].title
          : nextTask.value
            ? nextTask.value.title + " · " + nextTask.value.minutes + " 分钟"
            : "查看接下来的复习安排",
        action: activeReview.value[0]
          ? activeReview.value[0].source
            ? "打开来源页"
            : "查看测评"
          : nextTask.value
            ? "查看任务"
            : "查看复习计划",
      },
    })[activeMode.value],
);
const reviewLink = (point: { source?: Schema["SourceRef"] }) =>
  point.source
    ? {
        path: "/learning",
        query: {
          material: point.source.materialId,
          page: point.source.page,
          mode: "sprint",
          ...(!mockEnabled && point.source.chunkId
            ? { chunk: point.source.chunkId }
            : {}),
        },
      }
    : "/assessment";
const modeLink = computed(() => {
  const course = selected.value;
  if (!mockEnabled && !user.value) return { label: "登录后开始", to: "/auth" };
  if (!course) return { label: "添加首门课程", to: "/courses?create=1" };
  const material = reading.value;
  const materialsPath = { path: "/materials", query: { course: course.id } };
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
  if (activeMode.value === "sprint") {
    return {
      label: modeCopy.value.action,
      to: activeReview.value[0]
        ? reviewLink(activeReview.value[0])
        : nextTask.value
          ? taskLink(nextTask.value.key)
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
      ? `已纳入 ${coursePoints.value.filter((point) => point.included).length} 项知识点`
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
async function completeTask(key: string) {
  if (savingTask.value) return;
  taskError.value = "";
  taskNotice.value = "";
  if (mockEnabled) {
    const task = currentTasks.value.find((item) => item.key === key);
    if (task?.required) task.done = true;
    return;
  }
  const task = overview.value?.todayTasks.find((item) => item.taskKey === key);
  const plan = overview.value?.currentPlan;
  if (!task || !plan) return;
  savingTask.value = key;
  try {
    const result = await updateTaskProgress(
      plan.id,
      task,
      "completed",
      crypto.randomUUID(),
    );
    taskNotice.value = result.planImpact.reviewSuggested
      ? "已记录完成，计划可重新评估。"
      : "已记录任务完成。";
    await loadOverview();
  } catch (cause) {
    taskError.value =
      cause instanceof Error ? cause.message : "无法更新任务进度。";
  } finally {
    savingTask.value = "";
  }
}
const courseCode = (course: { id: string; name: string }) => {
  if (/^[a-z0-9]{2,4}$/i.test(course.id)) return course.id.toUpperCase();
  return course.name.trim().slice(0, 2).toUpperCase();
};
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
        <div class="eyebrow">
          {{ today }}<span v-if="mockEnabled"> · 演示日期</span>
        </div>
        <h1 id="workspace-title">
          {{ greeting
          }}{{ user ? `，${user.nickname}` : mockEnabled ? "，X同学" : "" }}
        </h1>
        <p class="intro" v-if="ready">
          今日 {{ requiredToday.length }} 项必做任务
        </p>
      </div>
      <div class="ep-actions">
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
    <p v-if="taskNotice" class="ep-banner" role="status">{{ taskNotice }}</p>

    <article v-if="selected" class="home-mode" :data-mode="activeMode">
      <span class="ep-metric-icon"
        ><component :is="modeCopy.icon" aria-hidden="true"
      /></span>
      <div>
        <div class="eyebrow">{{ modeCopy.label }}</div>
        <h2>
          {{
            reading && modeLink.label !== "选择是否诊断"
              ? modeCopy.title
              : selected.name
          }}
        </h2>
        <p v-if="activeMode === 'sprint' && nextExam">
          距{{ nextExam.name }}考试 {{ nextExam.days }} 天
        </p>
      </div>
      <div class="home-mode-links">
        <RouterLink class="ep-button primary home-primary" :to="modeLink.to"
          ><VideoPlay class="ep-icon" aria-hidden="true" />{{
            modeLink.label
          }}</RouterLink
        >
        <RouterLink
          v-if="
            pendingQuiz ||
            (activeMode !== 'focus' &&
              reading &&
              modeLink.label !== '选择是否诊断' &&
              modeLink.to !== '/assessment')
          "
          class="ep-button"
          :to="assessmentLink"
          >{{
            pendingQuiz
              ? "继续未完成测验"
              : activeMode === "fragment"
                ? "快速测验"
                : "按需诊断"
          }}</RouterLink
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
        <span class="ep-metric-icon"
          ><component :is="item.icon" aria-hidden="true"
        /></span>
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
        <p v-if="!todayTasks.length" class="ep-empty">
          {{
            !ready ? "等待数据" : planVersion ? "今日无安排" : "暂无今日任务"
          }}
        </p>
        <ul v-else class="ep-list home-task-list">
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
              to="/assessment"
              aria-label="按需参加诊断"
              @click="select(task.courseId)"
              ><Aim class="ep-icon" aria-hidden="true"
            /></RouterLink>
            <button
              v-else
              class="home-check"
              type="button"
              :aria-label="
                task.status === 'completed'
                  ? '已完成 ' + task.title
                  : '完成 ' + task.title
              "
              :disabled="!task.canComplete || Boolean(savingTask)"
              @click="completeTask(task.key)"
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
            </div>
            <time :datetime="task.start"
              ><Timer class="ep-icon" aria-hidden="true" />{{
                timeFormat.format(new Date(task.start))
              }}</time
            >
            <RouterLink
              class="ep-button ep-btn-sm"
              :to="task.assessment ? '/assessment' : taskLink(task.key)"
              :aria-label="'查看 ' + task.title"
              @click="task.assessment && select(task.courseId)"
              ><ArrowRight class="ep-icon" aria-hidden="true"
            /></RouterLink>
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
    <div class="home-grid home-lower">
      <article class="ep-card home-panel">
        <header class="ep-card-head">
          <h2>课程进度</h2>
          <RouterLink class="ep-button ep-btn-sm" to="/courses"
            >管理课程 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </header>
        <p v-if="!progress.length" class="ep-empty">暂无课程</p>
        <ul v-else class="ep-list home-course-list">
          <li
            v-for="(course, index) in progress"
            :key="course.id"
            :data-alt="index % 2 === 1"
          >
            <span class="course-code-badge" :data-alt="index % 2 === 1">{{
              courseCode(course)
            }}</span>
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
      <article class="ep-card home-panel">
        <header class="ep-card-head">
          <h2>需要加强</h2>
          <RouterLink class="ep-button ep-btn-sm tone-amber" to="/assessment"
            >查看测评 <ArrowRight class="ep-icon" aria-hidden="true"
          /></RouterLink>
        </header>
        <p v-if="reviewLoading" class="workflow-copy" role="status">
          正在查看测量记录…
        </p>
        <p v-else-if="reviewError || !activeReview.length" class="ep-empty">
          {{ reviewError || "暂无待加强知识点" }}
        </p>
        <ul v-else class="ep-list home-review">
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
    </div>
  </section>
</template>

<style scoped>
.home-head {
  margin-bottom: 25px;
}
.home-head .eyebrow {
  color: var(--muted);
}
.home-head h1 {
  margin: 11px 0 12px;
}
.home .home-primary {
  min-height: 41px;
  padding-inline: 15px;
}
.home-mode {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  min-height: 96px;
  padding: 16px 20px;
  border: 1px solid var(--line);
  border-inline-start: 3px solid var(--accent);
  border-radius: 10px;
  background: linear-gradient(
    90deg,
    var(--surface) 45%,
    color-mix(in srgb, var(--accent) 5%, var(--surface))
  );
  box-shadow: var(--shadow);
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
  font-size: 17px;
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.home-mode p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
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
  padding: 20px;
  font-size: 16px;
}
.home-workflow summary::after {
  content: "展开";
  color: var(--accent);
  font-size: 13px;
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
  gap: 4px;
  text-decoration: none;
}
.home-stats {
  gap: 0;
  border: 1px solid var(--line);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: var(--shadow);
  margin-block: 18px 20px;
}
.home-stat {
  display: flex;
  align-items: center;
  gap: 13px;
  min-height: 104px;
  border: 0;
  border-radius: 0;
  box-shadow: none;
  border-inline-end: 1px solid var(--line);
  padding: 18px 20px;
}
.home-stat:last-child {
  border-inline-end: 0;
}
.home-stat .ep-metric-icon {
  width: 42px;
  height: 42px;
  border-radius: 9px;
}
.home-stat[data-tone="slate"] .ep-metric-icon {
  color: #557483;
  background: color-mix(in srgb, #557483 12%, var(--surface));
}
.home-stat[data-tone="green"] .ep-metric-icon {
  color: var(--positive);
  background: var(--positive-soft);
}
.home-stat[data-tone="amber"] .ep-metric-icon {
  color: var(--warning);
  background: var(--warning-soft);
}
.home-stat .ep-stat-label {
  margin: 0 0 4px;
}
.home-stat-note {
  align-self: end;
  margin-inline-start: auto;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: end;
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
  grid-template-columns: minmax(0, 1.83fr) minmax(260px, 1fr);
}
.home-lower {
  grid-template-columns: minmax(0, 1.67fr) minmax(260px, 1fr);
}
.home-grid > .home-panel {
  padding: 0;
  overflow: hidden;
  margin: 0;
}
.home-panel header {
  min-height: 74px;
  padding: 16px 21px;
}
.home-panel .ep-empty {
  margin: 0 18px 18px;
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
  border-radius: 7px;
  padding: 0;
}
.home-task[data-done="true"] .home-check {
  background: #49b596;
  color: #ffffff;
  border-color: transparent;
  opacity: 1;
}
.home-task[data-optional="true"] .home-check {
  background: var(--soft);
  color: var(--accent);
}
.home-task-info {
  display: grid;
  gap: 2px;
  min-width: 0;
  padding-inline-start: 12px;
  border-inline-start: 3px solid var(--accent-fill);
  overflow-wrap: anywhere;
}
.home-task:nth-child(even) .home-task-info {
  border-inline-start-color: var(--accent-alt);
}
.home-task[data-optional="true"] .home-task-info {
  border-inline-start-color: #c88932;
}
.home-task-info small,
.home-task time,
.home-course-list small {
  color: var(--muted);
  font-size: 12px;
}
.home-task time {
  display: flex;
  align-items: center;
  gap: 5px;
  font-variant-numeric: tabular-nums;
}
.workflow-copy {
  margin: 0 21px 10px;
  font-size: 12px;
}
.home-pipeline {
  margin: 0 21px;
  gap: 0;
}
.home-pipeline li {
  position: relative;
}
.home-pipeline li:not(:last-child)::after {
  content: "";
  position: absolute;
  left: 14px;
  top: 38px;
  bottom: -10px;
  border-left: 1px solid var(--line);
  pointer-events: none;
}
.home-pipeline .ep-metric-icon {
  width: 29px;
  height: 29px;
  border-radius: 9px;
  background: var(--surface-alt);
  color: var(--muted);
  position: relative;
  z-index: 1;
}
.home-pipeline li:last-child .ep-metric-icon {
  background: var(--soft);
  color: var(--accent);
  border: 1px solid var(--soft-line);
}
.home-pipeline a {
  min-height: 52px;
  display: flex;
  align-items: center;
  gap: 11px;
  color: var(--ink);
  text-decoration: none;
  border-radius: 8px;
  padding-inline: 4px;
  transition: background 0.14s ease;
}
.home-pipeline a:hover {
  background: var(--surface-alt);
}
.home-pipeline small {
  display: block;
  color: var(--muted);
  font-size: 12px;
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
  border-radius: 8px;
  font-size: 12px;
}
.home-course-list,
.home-review {
  margin: 0 21px 20px;
  gap: 16px;
}
.home-course-list li {
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr) 40px;
  align-items: center;
  gap: 12px;
}
.course-code-badge {
  width: 40px;
  height: 40px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 750;
  letter-spacing: 0.04em;
  color: var(--accent);
  background: var(--soft);
  border: 1px solid var(--soft-line);
}
.course-code-badge[data-alt="true"] {
  color: var(--accent-alt);
  background: color-mix(in srgb, var(--accent-alt) 10%, var(--surface));
  border-color: color-mix(in srgb, var(--accent-alt) 24%, var(--line));
}
.home-course-list li .ep-meter::-webkit-progress-value {
  background: var(--accent-fill);
}
.home-course-list li[data-alt="true"] .ep-meter::-webkit-progress-value {
  background: var(--accent-alt);
}
.home-course-list li > strong:last-child {
  text-align: right;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.home-review .ep-meter::-webkit-progress-value {
  background: #c88932;
}
.home-review strong {
  color: var(--warning);
  font-size: 12px;
}
.home-review a {
  font-weight: 650;
  text-decoration: none;
}
@media (max-width: 1180px) {
  .home-stat-note {
    display: none;
  }
}
@media (max-width: 900px) {
  .home-upper,
  .home-lower {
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
</style>
