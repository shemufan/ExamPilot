import { describe, it, expect, vi } from "vitest";
import {
  chooseDraft,
  nextView,
  moveStart,
  pastVersions,
} from "../../src/features/plan/planNavigation";
import { manualPreview } from "../../src/features/plan/manualPreview";
import {
  createManualAdjustmentDraft,
  patchPlanDraft,
  confirmPlanDraft,
  updateTaskProgress,
} from "../../src/features/plan/api";
import type { components } from "../../src/types/api.generated";

vi.mock("../../src/features/plan/api", () => ({
  createManualAdjustmentDraft: vi.fn(),
  patchPlanDraft: vi.fn(),
  confirmPlanDraft: vi.fn(),
  updateTaskProgress: vi.fn(),
}));
const draft = {
  draftId: "d1",
  basePlanVersionId: "v2",
  status: "draft",
  stale: false,
  createdAt: "2026-12-10T19:00:00+08:00",
  mode: "replan",
  revision: 1,
  canConfirm: true,
  feasibility: "feasible",
} as const;
describe("plan navigation", () => {
  it("keeps V2 active for an expired or superseded link after publication", () => {
    const rows = [
      { ...draft, stale: true },
      { ...draft, basePlanVersionId: "v1" },
      { ...draft, status: "confirmed" as const },
    ];
    expect(chooseDraft(rows, "v2", "d1")).toBeUndefined();
    expect(nextView("v2", undefined, "d1")).toBe("current");
  });
  it("previews only explicitly requested drafts when an active version exists", () => {
    expect(nextView("v2", draft)).toBe("current");
    expect(nextView("v2", draft, "d1")).toBe("draft");
    expect(nextView(null, { ...draft, basePlanVersionId: null })).toBe("draft");
  });
  it("ignores expired times and unedited manual copies, keeps fixable conflicts", () => {
    const valid = {
      ...draft,
      draftId: "ok",
      feasibility: "proven_insufficient" as const,
      canConfirm: false,
    };
    expect(
      chooseDraft(
        [
          { ...draft, canConfirm: false },
          { ...draft, mode: "manual_adjustment" },
          valid,
        ],
        "v2",
      ),
    ).toEqual(valid);
  });
  it("shows V2 once and lists only previous versions in descending order", () => {
    expect(
      pastVersions(
        [
          { id: "v2", versionNumber: 2, status: "active" },
          { id: "v1", versionNumber: 1, status: "superseded" },
        ],
        "v2",
      ).map((v) => v.id),
    ).toEqual(["v1"]);
  });
  it("reuses requests after a lost response without changing the current plan", async () => {
    const create = vi.mocked(createManualAdjustmentDraft),
      edit = vi.mocked(patchPlanDraft);
    const base = {
      ...draft,
      mode: "manual_adjustment",
    } as components["schemas"]["PlanDraft"];
    create
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(base);
    edit
      .mockRejectedValueOnce(new Error("timeout"))
      .mockResolvedValueOnce({ ...base, revision: 2 });
    const preview = manualPreview({ id: "v2", courseIds: ["java"] });
    const attempt = () => preview("task", moveStart("2026-12-17", "20:15"));
    await expect(attempt()).rejects.toThrow("offline");
    await expect(attempt()).rejects.toThrow("timeout");
    const updated = await attempt();
    expect(create.mock.calls[0]).toEqual(create.mock.calls[1]);
    expect(create).toHaveBeenCalledTimes(2);
    expect(edit.mock.calls[0]).toEqual(edit.mock.calls[1]);
    expect(edit.mock.calls[0][2]).toEqual([
      { taskKey: "task", fixedStartAt: "2026-12-17T20:15:00+08:00" },
    ]);
    expect(chooseDraft([updated], "v2")).toBe(updated);
    expect(confirmPlanDraft).not.toHaveBeenCalled();
    expect(updateTaskProgress).not.toHaveBeenCalled();
  });
});
