import { afterEach, describe, expect, it } from "vitest";
import {
  chatThreadKey,
  chatTurnToCreateRequest,
  clearAllCachedPlanChats,
  clearInFlightPlanJob,
  getCachedPlanChat,
  getInFlightPlanJob,
  getLastPlanChatVersionId,
  invalidateCachedPlanChat,
  isThreadCleared,
  markThreadCleared,
  planChatMessageToTurn,
  setCachedPlanChat,
  setInFlightPlanJob,
} from "../../src/features/plan/chatHistory";
import type { ChatTurn } from "../../src/features/plan/PlanCopilotChat.vue";
import type { components } from "../../src/types/api.generated";

type Schema = components["schemas"];

afterEach(() => {
  clearAllCachedPlanChats();
});

describe("plan chat history cache & serialization", () => {
  it("isolates cached conversations by userId and planVersionId", () => {
    const turnA: ChatTurn = {
      id: "u-1",
      role: "user",
      createdAt: 1700000000000,
      content: "这周专攻软件工程",
      courseNames: ["软件工程"],
    };
    const turnB: ChatTurn = {
      id: "u-2",
      role: "user",
      createdAt: 1700000001000,
      content: "安排计网冲刺",
      courseNames: ["计算机网络"],
    };

    expect(chatThreadKey(null)).toBe("workspace");
    expect(chatThreadKey("plan-1")).toBe("version:plan-1");

    setCachedPlanChat("user-1", "plan-1", [turnA]);
    setCachedPlanChat("user-1", "plan-2", [turnB]);
    setCachedPlanChat("user-2", "plan-1", []);

    expect(
      getCachedPlanChat("user-1", "plan-1")?.map((t) => t.content),
    ).toEqual(["这周专攻软件工程"]);
    expect(
      getCachedPlanChat("user-1", "plan-2")?.map((t) => t.content),
    ).toEqual(["安排计网冲刺"]);
    expect(getCachedPlanChat("user-2", "plan-1")).toEqual([]);
    expect(getLastPlanChatVersionId("user-1")).toBe("plan-2");

    // Restored cache turns finalize streaming state and disable re-bounce animation
    expect(getCachedPlanChat("user-1", "plan-1")?.[0].restored).toBe(true);

    markThreadCleared("user-1", "plan-1");
    expect(isThreadCleared("user-1", "plan-1")).toBe(true);
    expect(getCachedPlanChat("user-1", "plan-1")).toEqual([]);
    expect(getCachedPlanChat("user-1", "plan-2")).toHaveLength(1);

    invalidateCachedPlanChat("user-1", "plan-1");
    expect(isThreadCleared("user-1", "plan-1")).toBe(false);
    expect(getCachedPlanChat("user-1", "plan-1")).toBeUndefined();
  });

  it("serializes rich assistant turns safely within API limits and hydrates back cleanly", () => {
    const richTurn: ChatTurn = {
      id: "ai-100",
      role: "assistant",
      createdAt: 1700000002000,
      courseNames: ["软件工程"],
      intent: "course_question",
      routedBy: "llm",
      originalPrompt: "什么是耦合度？",
      suggestedAction: "open_materials",
      sources: [
        {
          materialId: "11111111-1111-4111-8111-111111111111",
          fileName: "ch1.pdf",
          page: 12,
        },
      ],
      content: "耦合度衡量模块之间的依赖强弱。",
      displayedContent: "耦合度",
      status: "streaming",
      elapsedSeconds: 4.56,
      stageHistory: [
        {
          stage: "route_intent",
          title: "AI 意图理解与智能体调度",
          detail: "课程概念提问",
          done: true,
        },
      ],
      thinkingSteps: ["定位软件工程第 1 章模块设计要点"],
      thinkingOpen: true,
      draftId: "22222222-2222-4222-8222-222222222222",
    };

    const req = chatTurnToCreateRequest(
      richTurn,
      "33333333-3333-4333-8333-333333333333",
      { status: "done" },
    );
    expect(req.planVersionId).toBe("33333333-3333-4333-8333-333333333333");
    expect(req.clientTurnId).toBe("ai-100");
    expect(req.status).toBe("done");
    expect(req.elapsedSeconds).toBe(4.6);
    expect(req.sources).toEqual(richTurn.sources);
    expect(req.thinkingSteps).toEqual(["定位软件工程第 1 章模块设计要点"]);

    const wireMessage: Schema["PlanChatMessage"] = {
      id: "44444444-4444-4444-8444-444444444444",
      clientTurnId: req.clientTurnId,
      planVersionId: req.planVersionId ?? null,
      role: req.role,
      content: req.content,
      createdAt: "2026-12-18T09:30:00Z",
      status: req.status,
      courseNames: req.courseNames,
      intent: req.intent,
      routedBy: req.routedBy,
      originalPrompt: req.originalPrompt,
      suggestedAction: req.suggestedAction,
      sources: req.sources,
      elapsedSeconds: req.elapsedSeconds,
      stageHistory: req.stageHistory,
      thinkingSteps: req.thinkingSteps,
      draftId: req.draftId,
    };

    const hydrated = planChatMessageToTurn(wireMessage);
    expect(hydrated.id).toBe("ai-100");
    expect(hydrated.displayedContent).toBe(richTurn.content);
    expect(hydrated.thinkingOpen).toBe(false);
    expect(hydrated.restored).toBe(true);
    expect(hydrated.sources).toEqual(richTurn.sources);
    expect(hydrated.draftId).toBe("22222222-2222-4222-8222-222222222222");
  });

  it("tracks and isolates in-flight background jobs per user across route switches", () => {
    setInFlightPlanJob("u1", {
      kind: "plan",
      jobId: "job-1",
      turnId: "ai-1",
      targetPlanVersionId: "v1",
      instruction: "帮我安排复习",
      courseNames: ["软件工程"],
      startedAt: 1700000000000,
    });
    expect(getInFlightPlanJob("u1")?.jobId).toBe("job-1");
    expect(getInFlightPlanJob("u2")).toBeUndefined();
    clearInFlightPlanJob("u1");
    expect(getInFlightPlanJob("u1")).toBeUndefined();
  });
});
