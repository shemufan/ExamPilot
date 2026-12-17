import { beforeEach, describe, expect, it } from "vitest";
import { dismissToast, showToast, useToast } from "../../src/workspace/toast";

describe("全局 Toast 提示", () => {
  beforeEach(() => {
    dismissToast();
  });

  it("忽略空文案并规范化提示内容与最小时长", () => {
    const { currentToast } = useToast();
    expect(showToast("   ")).toBe(0);
    expect(currentToast.value).toBeNull();

    const id = showToast("  已保存设置  ", "info", 300);
    expect(id).toBeGreaterThan(0);
    expect(currentToast.value).toEqual({
      id,
      message: "已保存设置",
      tone: "info",
      durationMs: 1200,
    });
  });

  it("按 id 精准关闭且不误伤新提示", () => {
    const { currentToast } = useToast();
    const first = showToast("第一条提示");
    const second = showToast("第二条提示", "warning");

    dismissToast(first);
    expect(currentToast.value?.id).toBe(second);
    expect(currentToast.value?.tone).toBe("warning");

    dismissToast(second);
    expect(currentToast.value).toBeNull();
  });
});
