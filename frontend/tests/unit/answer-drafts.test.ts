import { afterEach, describe, expect, it } from "vitest";
import {
  findDraft,
  restoreAnswers,
  saveDraft,
} from "../../src/features/assessment/answerDrafts";
import { clearSession, useSession } from "../../src/workspace/session";
import type { components } from "../../src/types/api.generated";

function signIn(id: string) {
  useSession().user.value = { id, username: id, nickname: id, revision: 1 };
}
const paper: components["schemas"]["Assessment"] = {
  id: "quiz",
  courseId: "os",
  kind: "diagnostic",
  status: "ready",
  questionCount: 1,
  createdAt: "2026-12-12T08:00:00Z",
  submissionId: null,
  questions: [
    {
      id: "q",
      knowledgePointId: "k",
      stem: "请选择",
      options: [
        { id: "A", text: "选项一" },
        { id: "B", text: "选项二" },
      ],
    },
  ],
};
afterEach(clearSession);
describe("answer drafts", () => {
  it("keeps each course and assessment separate and clears just the submitted draft", () => {
    signIn("student");
    saveDraft("os", "quiz", { q: "A" });
    saveDraft("os", "other", { q: "B" });
    saveDraft("net", "quiz", { q: "B" });
    expect(findDraft("os")?.assessment).toBe("other");
    expect(restoreAnswers(paper)).toEqual({ q: "A" });
    saveDraft("os", "quiz", {});
    expect(restoreAnswers(paper)).toEqual({});
    expect(findDraft("net", "quiz")?.answers).toEqual({ q: "B" });
    expect(findDraft("os")?.assessment).toBe("other");
  });
  it("rejects removed questions, obsolete options and submitted papers", () => {
    signIn("student");
    saveDraft("os", "quiz", { q: "C", removed: "B" });
    expect(restoreAnswers(paper)).toEqual({});
    saveDraft("os", "quiz", { q: "B" });
    expect(restoreAnswers({ ...paper, status: "submitted" })).toEqual({});
  });
  it("clears drafts at the account boundary", () => {
    signIn("student");
    saveDraft("os", "quiz", { q: "A" });
    signIn("another");
    expect(findDraft("os")).toBeUndefined();
    signIn("student");
    expect(findDraft("os")).toBeUndefined();
  });
});
