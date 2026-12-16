import type { components } from "../types/api.generated";

type Task = components["schemas"]["StudyTask"];

const recoverableReasons = new Set([
  "OVERDUE",
  "TASK_OVERLAP",
  "BUSY_OVERLAP",
  "OUTSIDE_AVAILABILITY",
  "DAILY_LIMIT_EXCEEDED",
  "FIXED_SLOT_CONFLICT",
]);

export function canStudy(
  task: Pick<Task, "executionState"> & Partial<Pick<Task, "executionReasons">>,
) {
  return (
    task.executionState === "valid" ||
    (task.executionState === "needs_adjustment" &&
      !!task.executionReasons?.length &&
      task.executionReasons.every((code) => recoverableReasons.has(code)))
  );
}

export function taskLabel(
  task: Pick<Task, "executionState" | "executionReasons" | "overdue">,
) {
  if (task.executionState === "unavailable")
    return task.executionReasons.includes("COURSE_UNAVAILABLE")
      ? "课程失效"
      : "资料失效";
  if (task.executionReasons.includes("DEPENDENCY_UNMET"))
    return "前置任务未完成";
  if (task.executionReasons.includes("EXAM_DEADLINE")) return "考试时间冲突";
  return task.overdue ? "已逾期" : "时间冲突";
}

export function taskBadgeTone(
  task: Pick<Task, "executionState"> & Partial<Pick<Task, "executionReasons">>,
): "warning" | "danger" {
  return canStudy(task) ? "warning" : "danger";
}

export function taskReading(
  task: Pick<
    Task,
    "sourceRefs" | "executionState" | "kind" | "courseId" | "taskKey"
  > &
    Partial<Pick<Task, "executionReasons">>,
  plan?: string,
) {
  const source = task.sourceRefs?.find((ref) => ref.valid);
  if (!source || !canStudy(task) || task.kind === "optional_diagnostic") return;
  return {
    path: "/learning",
    query: {
      course: task.courseId,
      material: source.materialId,
      page: source.page,
      chunk: source.chunkId,
      ...(plan ? { task: task.taskKey, plan } : {}),
    },
  };
}

export function nearestExam<T extends { examAt: string | null }>(
  courses: T[],
  now = Date.now(),
) {
  return courses
    .filter((c) => c.examAt && Date.parse(c.examAt) > now)
    .sort((a, b) => Date.parse(a.examAt!) - Date.parse(b.examAt!))[0];
}

export function fragmentChoice(
  hasQuiz: boolean,
  hasNotes: boolean,
  hasCards: boolean,
  canTest: boolean,
) {
  if (hasQuiz) return "quiz";
  if (hasNotes) return "notes";
  if (hasCards) return "cards";
  return canTest ? "test" : "prepare";
}

export type FragmentDuration = 3 | 5 | 10 | 15;

export function fragmentRecommendation(
  minutes: FragmentDuration,
  state: {
    hasQuiz: boolean;
    hasNotes: boolean;
    hasCards: boolean;
    canTest: boolean;
    hasShortTask?: boolean;
  },
): {
  kind: "quiz" | "cards" | "notes" | "test" | "task" | "prepare";
  title: string;
  action: string;
  subtitle: string;
  quizMinutes?: FragmentDuration;
} {
  if (state.hasQuiz) {
    return {
      kind: "quiz",
      title: "接着上次的测验",
      action: "继续答题",
      subtitle: "有尚未交卷的测验草稿，利用碎片时间即可完成。",
    };
  }
  if (minutes === 3) {
    if (state.hasCards) {
      return {
        kind: "cards",
        title: "3 分钟速览知识卡片",
        action: "回顾知识卡片",
        subtitle: "快速翻看 3–5 张核心知识点卡片，唤醒记忆。",
      };
    }
    if (state.hasNotes) {
      return {
        kind: "notes",
        title: "3 分钟回顾重点笔记",
        action: "查看重点笔记",
        subtitle: "翻阅已标注的关键笔记与摘录。",
      };
    }
    if (state.canTest) {
      return {
        kind: "test",
        title: "3 分钟小测（1–2 题）",
        action: "开始短测",
        subtitle: "快速抽查 1–2 个考点巩固印象。",
        quizMinutes: 3,
      };
    }
  } else if (minutes === 5) {
    if (state.hasNotes) {
      return {
        kind: "notes",
        title: "5 分钟重点笔记回顾",
        action: "查看重点笔记",
        subtitle: "集中回顾本课重点笔记与高亮标注。",
      };
    }
    if (state.hasCards) {
      return {
        kind: "cards",
        title: "5 分钟知识卡片记忆",
        action: "回顾知识卡片",
        subtitle: "翻卡检验核心概念与公式掌握度。",
      };
    }
    if (state.canTest) {
      return {
        kind: "test",
        title: "5 分钟快速测验（2 题）",
        action: "开始短测",
        subtitle: "做 2 道针对性题目检验掌握情况。",
        quizMinutes: 5,
      };
    }
  } else if (minutes === 10) {
    if (state.canTest) {
      return {
        kind: "test",
        title: "10 分钟专项短测（5 题）",
        action: "开始短测",
        subtitle: "5 道题快速定位薄弱点，结果不自动改写计划。",
        quizMinutes: 10,
      };
    }
    if (state.hasCards) {
      return {
        kind: "cards",
        title: "10 分钟系统刷卡片",
        action: "回顾知识卡片",
        subtitle: "连续过一遍本课核心知识卡片与来源页。",
      };
    }
    if (state.hasNotes) {
      return {
        kind: "notes",
        title: "10 分钟精读重点笔记",
        action: "查看重点笔记",
        subtitle: "结合讲义原文复盘全部重点笔记。",
      };
    }
  } else {
    if (state.hasShortTask) {
      return {
        kind: "task",
        title: "15 分钟推进一项今日任务",
        action: "开始复习",
        subtitle: "直接打开对应资料页，学完可随手保存剩余时间或标记完成。",
      };
    }
    if (state.canTest) {
      return {
        kind: "test",
        title: "15 分钟小测复测（7 题）",
        action: "开始短测",
        subtitle: "完成 7 道题的小测，及时刷新知识点测量分。",
        quizMinutes: 15,
      };
    }
    if (state.hasNotes) {
      return {
        kind: "notes",
        title: "15 分钟笔记与原文复盘",
        action: "查看重点笔记",
        subtitle: "对照原文逐条复盘本课笔记与关联考点。",
      };
    }
    if (state.hasCards) {
      return {
        kind: "cards",
        title: "15 分钟知识卡片深度回顾",
        action: "回顾知识卡片",
        subtitle: "逐张核对知识卡片并回看对应讲义页。",
      };
    }
  }
  return {
    kind: "prepare",
    title: "准备复习内容",
    action: "查看课程资料",
    subtitle: "上传或检查课程 PDF 后即可开启碎片复习。",
  };
}
