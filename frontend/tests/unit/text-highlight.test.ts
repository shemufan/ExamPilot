import { describe, expect, it } from "vitest";
import {
  buildHighlightSegments,
  extractQueryTermsForText,
} from "../../src/components/textHighlight";

describe("textHighlight", () => {
  it("splits Chinese question phrases so source search highlights relevant terms and sentences", () => {
    const text =
      "计算机系统由硬件系统和软件系统两大部分组成。本章重点介绍性能评测指标。";
    const segments = buildHighlightSegments(text, {
      query: "计算机系统有哪些组成",
    });

    const matched = segments.filter((s) => s.match).map((s) => s.text);
    expect(matched).toEqual(["计算机系统", "组成"]);
    expect(
      segments.some(
        (s) => s.relevantSentence && s.text.includes("由硬件系统和软件系统"),
      ),
    ).toBe(true);
    expect(
      segments.some(
        (s) => !s.relevantSentence && s.text.includes("本章重点介绍"),
      ),
    ).toBe(true);
    expect(segments.map((s) => s.text).join("")).toBe(text);
  });

  it("extracts verbatim CJK sub-terms when compound query differs slightly from source text", () => {
    const text = "现代计算机由运算器、控制器、存储器、输入和输出设备构成。";
    const terms = extractQueryTermsForText("计算机系统的组成部分", text);
    expect(terms).toContain("计算机");

    const segments = buildHighlightSegments(text, {
      query: "计算机系统的组成部分",
    });
    expect(segments.filter((s) => s.match).map((s) => s.text)).toEqual([
      "计算机",
    ]);
  });

  it("handles comparison questions and English/mixed technical terms", () => {
    const text = "Cache 与主存之间采用组相联映射方式，提高命中率。";
    const segments = buildHighlightSegments(text, {
      query: "请解释Cache映射方式是什么",
    });
    expect(segments.filter((s) => s.match).map((s) => s.text)).toEqual([
      "Cache",
      "映射方式",
    ]);
  });

  it("keeps verified phrases mode strictly verbatim without query expansion", () => {
    const text = "轮转调度使用时间片，任务依次获得处理器。";
    const segments = buildHighlightSegments(text, {
      phrases: ["时间片", "不存在的词"],
    });
    expect(segments.filter((s) => s.match).map((s) => s.text)).toEqual([
      "时间片",
    ]);
    expect(segments.every((s) => !s.relevantSentence)).toBe(true);
  });
});
