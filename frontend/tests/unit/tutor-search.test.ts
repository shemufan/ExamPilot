import { describe, expect, it } from "vitest";
import type { components } from "../../src/types/api.generated";
import {
  extractSearchTerms,
  findEvidenceMatch,
} from "../../src/features/tutor/search";

type Schema = components["schemas"];

const osMaterial: Schema["Material"] = {
  id: "os-sample",
  courseId: "os",
  fileName: "操作系统示例讲义.pdf",
  sizeBytes: 1024,
  pageCount: 2,
  status: "ready",
  revision: 1,
  unparsedPages: [],
  jobId: "job-os",
  createdAt: "2026-12-01T00:00:00Z",
};

const osPages: Schema["MaterialPage"][] = [
  {
    page: 1,
    parsed: true,
    text: "进程同步协调并发进程的执行顺序。信号量的 P 操作申请资源，V 操作释放资源。",
  },
  {
    page: 2,
    parsed: true,
    text: "死锁涉及相互等待。银行家算法检查是否存在能让所有进程完成的安全序列。",
  },
];

const cnMaterial: Schema["Material"] = {
  ...osMaterial,
  id: "cn-sample",
  courseId: "cn",
  fileName: "计算机网络示例讲义.pdf",
  jobId: "job-cn",
};

const cnPages: Schema["MaterialPage"][] = [
  {
    page: 1,
    parsed: true,
    text: "滑动窗口允许发送方在确认到达前发送多个数据段，TCP 累计确认表示接收进度。",
  },
];

describe("tutor source lookup", () => {
  it("matches direct terms, natural Chinese questions, and short English acronyms", () => {
    expect(extractSearchTerms("OS 与 TCP 区别")).toContain("os");
    expect(extractSearchTerms("OS 与 TCP 区别")).toContain("tcp");

    const questionHit = findEvidenceMatch(
      [{ item: osMaterial, pages: osPages }],
      "什么是信号量？",
    );
    expect(questionHit?.page.page).toBe(1);

    const bankerHit = findEvidenceMatch(
      [{ item: osMaterial, pages: osPages }],
      "银行家算法有什么作用",
    );
    expect(bankerHit?.page.page).toBe(2);

    const tcpHit = findEvidenceMatch(
      [{ item: cnMaterial, pages: cnPages }],
      "TCP",
    );
    expect(tcpHit?.page.page).toBe(1);
  });

  it("returns null when no evidence exists in the selected course", () => {
    expect(
      findEvidenceMatch([{ item: cnMaterial, pages: cnPages }], "银行家算法"),
    ).toBeNull();
  });
});
