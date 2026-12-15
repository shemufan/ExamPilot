import { expect, it } from "vitest";
import { renderDescription } from "../../src/features/materials/description";
it("支持 Markdown 和常用的行内、独立公式分隔符", () => {
  const html = renderDescription(
    "**极限** $x^2$ 与 \\(a_1\\)\n\n$$\\frac{1}{2}$$\n\n\\[E=mc^2\\]",
  );
  expect(html).toContain("<strong>极限</strong>");
  expect(html.match(/class="katex"/g)).toHaveLength(4);
  expect(html.match(/class="katex-display"/g)).toHaveLength(2);
});
it("禁用原始 HTML、外链图片和不可信的数学指令", () => {
  const html = renderDescription(
    "<script>alert(1)</script> ![x](http://example.com) $\\href{javascript:alert(1)}{bad}$",
  );
  expect(html).not.toMatch(/<script|<img|<a /);
  expect(renderDescription("无效 $\\bad{1}$")).toContain("<code>");
});
