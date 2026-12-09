import { mockEnabled } from "../../api";
import { browserState } from "../../workspace/storage";
import type { components } from "../../types/api.generated";

type Decision = components["schemas"]["DiagnosticDecision"];
type DemoQuestion = {
  id: string;
  stem: string;
  options: string[];
  answer: number;
  page: number;
};
export const questionsByCourse: Record<string, DemoQuestion[]> = {
  os: [
    {
      id: "os-1",
      stem: "信号量 P 操作的作用是什么？",
      options: ["释放资源", "申请资源", "创建进程"],
      answer: 1,
      page: 1,
    },
    {
      id: "os-2",
      stem: "信号量 V 操作的作用是什么？",
      options: ["发送数据", "关闭进程", "释放资源"],
      answer: 2,
      page: 1,
    },
    {
      id: "os-3",
      stem: "银行家算法检查什么？",
      options: ["安全序列", "路由表", "TCP 窗口"],
      answer: 0,
      page: 2,
    },
  ],
  cn: [
    {
      id: "cn-1",
      stem: "滑动窗口允许发送方执行哪项操作？",
      options: ["未收到确认时继续发送", "停止所有传输", "替代路由"],
      answer: 0,
      page: 1,
    },
    {
      id: "cn-2",
      stem: "累计确认表示什么？",
      options: ["缓存大小", "接收进度", "端口类型"],
      answer: 1,
      page: 1,
    },
    {
      id: "cn-3",
      stem: "流量控制主要保护什么？",
      options: ["数据包路由", "发送端带宽", "接收端缓冲区"],
      answer: 2,
      page: 2,
    },
  ],
};

export const demoAttempts = browserState<
  Record<
    string,
    {
      decision: Decision;
      measuredScore: number | null;
      missedQuestionIds?: string[];
    }
  >
>("ep-demo-measurements", {}, mockEnabled ? "localStorage" : undefined).value;
export function chooseDemo(
  courseId: string,
  decision: "deferred" | "skipped" | "participating",
) {
  demoAttempts[courseId] = {
    decision,
    measuredScore: demoAttempts[courseId]?.measuredScore ?? null,
    missedQuestionIds: demoAttempts[courseId]?.missedQuestionIds,
  };
}

export function scoreDemo(
  questions: DemoQuestion[],
  answers: Record<string, number>,
) {
  if (
    !questions.length ||
    questions.some(
      (question) =>
        !Number.isInteger(answers[question.id]) ||
        !question.options[answers[question.id]],
    )
  )
    return null;
  const correct = questions.filter(
    (question) => answers[question.id] === question.answer,
  ).length;
  return { correct, score: Math.round((correct / questions.length) * 100) };
}
