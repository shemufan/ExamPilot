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

it("旧说明按句分点且常见公式可读，原有的 Markdown 和行内代码不被改写", () => {
  const html = renderDescription("图记作 G=(V,E)。顶点数为 |V|。度记为 d(v)。");
  expect(html.match(/<li>/g)).toHaveLength(2);
  expect(html.match(/class="katex"/g)).toHaveLength(3);
  expect(
    renderDescription("平方 x^2 和分数 \\frac{1}{2}").match(/class="katex"/g),
  ).toHaveLength(2);
  expect(renderDescription("`x^2`。**原文**。")).toContain(
    "<code>x^2</code>。<strong>原文</strong>",
  );
});
it("支持模型返回的 Markdown 围栏和公式两侧空格", () => {
  const html = renderDescription("```markdown\n**面积**\n\n- $ x^2 $\n```");
  expect(html).toContain("<strong>面积</strong>");
  expect(html).toContain('<li><span class="katex">');
});
