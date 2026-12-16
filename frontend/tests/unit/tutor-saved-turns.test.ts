import { afterEach, expect, it, vi } from "vitest";
import { ref } from "vue";
import {
  useSavedTurns,
  type HistoryTurn,
} from "../../src/features/tutor/savedTurns";
const turn: HistoryTurn = {
  id: "one",
  mode: "qa",
  question: "TCP",
  evidence: [],
  limitations: [],
  answerParts: [
    { type: "course_evidence", text: "answer", highlights: [], sources: [] },
  ],
};
afterEach(() => {
  vi.unstubAllGlobals();
});
it("保存和删除检索与问答快照，按课程和账号隔离", () => {
  const data = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => data.get(k),
    setItem: (k: string, v: string) => data.set(k, v),
    removeItem: (k: string) => data.delete(k),
  });
  const user = ref("u1"),
    course = ref("c1");
  const load = () =>
    useSavedTurns(
      () => user.value,
      () => course.value,
    );
  const s = load();
  expect(s.change(turn.id, turn)).toBe(true);
  const second = {
    ...turn,
    id: "two",
    mode: "search" as const,
    answerParts: [],
  };
  expect(s.change(second.id, second)).toBe(true);
  expect(s.savedLabel(second)).toEqual("已保存");
  user.value = "u2";
  expect(s.saved.value).toEqual([]);
  course.value = "c2";
  user.value = "u1";
  expect(s.saved.value).toEqual([]);
  course.value = "c1";
  expect(load().saved.value.map((t) => t.mode)).toEqual(["search", "qa"]);
  s.change("two");
  expect(load().saved.value[0].answerParts[0].text).toBe("answer");
  s.change("one");
  expect(load().saved.value).toEqual([]);
});
it("默认关闭自动保存，开启后按账号记住选择，同一记录分页更新不会重复", () => {
  const data = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => data.get(k),
    setItem: (k: string, v: string) => data.set(k, v),
    removeItem: (k: string) => data.delete(k),
  });
  const user = ref("one");
  const load = () =>
    useSavedTurns(
      () => user.value,
      () => "c",
    );
  const s = load();
  s.saveResult(turn);
  expect(s.saved.value).toHaveLength(0);
  s.toggleAutoSave();
  s.saveResult(turn);
  s.saveResult(turn);
  expect(s.saved.value).toHaveLength(1);
  expect(load().autoSave.value).toBe(true);
  user.value = "other";
  expect(s.autoSave.value).toBe(false);
  user.value = "one";
  s.toggleAutoSave();
  s.saveResult({ ...turn, id: "two" });
  expect(load().saved.value).toHaveLength(1);
});
it("浏览器禁止存储时不显示虚假的保存成功", () => {
  vi.stubGlobal("localStorage", {
    getItem: () => null,
    setItem: () => {
      throw Error("quota");
    },
  });
  const s = useSavedTurns(
    () => "u",
    () => "c",
  );
  expect(s.change(turn.id, turn)).toBe(false);
  expect(s.warning.value).toContain("无法更新");
  expect(s.savedLabel(turn)).toEqual("保存");
});
