import MarkdownIt from "markdown-it";
import katex from "katex";

// Descriptions may come from uploaded course content. Never load third-party
// images, pass through raw HTML, or allow trusted TeX commands.
const md = new MarkdownIt({
  html: false,
  breaks: true,
  linkify: false,
}).disable(["image", "link", "autolink", "reference"]);
const delimiters = [
  ["$$", "$$"],
  ["\\[", "\\]"],
  ["\\(", "\\)"],
  ["$", "$"],
] as const;
md.inline.ruler.before("escape", "math", (state, silent) => {
  const start = state.pos;
  const pair = delimiters.find(([open]) => state.src.startsWith(open, start));
  if (!pair) return false;
  const [open, close] = pair;
  const begin = start + open.length;
  if (open === "$" && /\s/.test(state.src[begin] ?? "")) return false;
  let end = state.src.indexOf(close, begin);
  while (end !== -1 && end < state.posMax && state.src[end - 1] === "\\")
    end = state.src.indexOf(close, end + close.length);
  if (
    end < begin ||
    end + close.length > state.posMax ||
    (open === "$" && /\s/.test(state.src[end - 1]))
  )
    return false;
  const latex = state.src.slice(begin, end).trim();
  if (!latex) return false;
  if (!silent) {
    const token = state.push("math", "", 0);
    token.content = latex;
    token.markup = open;
  }
  state.pos = end + close.length;
  return true;
});
md.renderer.rules.math = (tokens, index) => {
  const { content, markup } = tokens[index];
  try {
    return katex.renderToString(content, {
      displayMode: markup === "$$" || markup === "\\[",
      trust: false,
      throwOnError: true,
      strict: "ignore",
      maxExpand: 300,
      maxSize: 10,
    });
  } catch {
    return "<code>" + md.utils.escapeHtml(content) + "</code>";
  }
};
export function renderDescription(source: string) {
  return md.render(source);
}
