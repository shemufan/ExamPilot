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
  if (open === "$" && state.src[begin] === "$") return false;
  let end = state.src.indexOf(close, begin);
  while (end !== -1 && end < state.posMax && state.src[end - 1] === "\\")
    end = state.src.indexOf(close, end + close.length);
  if (
    end < begin ||
    end + close.length > state.posMax ||
    (open === "$" &&
      (/\n/.test(state.src.slice(begin, end)) ||
        /\d/.test(state.src[end + 1] ?? "")))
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
// Only format legacy, single-paragraph prose. Never change the stored source,
// split authored Markdown, or reinterpret code spans and explicit formulas.
function prepare(source: string) {
  const value = source
    .trim()
    .replace(/^```(?:md|markdown)\s*\n([\s\S]*?)\n```$/i, "$1");
  if (/[\n$`]|\\[([]|\*\*|^[-#>+] |^\d+[.)] /.test(value)) return value;
  const formula =
    /\b[A-Za-z]\s*=\s*\([A-Za-z](?:\s*,\s*[A-Za-z])+\)|\b[A-Za-z]\([A-Za-z]\)|\|[A-Za-z]\||\\(?:frac|sqrt|sum|int|lim|log|alpha|beta|theta|pi)(?![a-zA-Z])(?:\{[^{}\n]+\}){0,2}|(?<![A-Za-z0-9_])[A-Za-z](?:[_^](?:\{[^{}\n]+\}|[a-zA-Z0-9]+))+(?![a-zA-Z0-9_])/g;
  const rows = value.split(/(?<=。)\s*(?=[\u3400-\u9fffA-Za-z0-9（])/);
  const format = (text: string) =>
    text.replace(formula, (expr) => "$" + expr + "$");
  if (rows.length < 2) return format(value);
  const [lead, ...rest] = rows;
  return (
    format(lead) + "\n\n" + rest.map((row) => "- " + format(row)).join("\n")
  );
}

export function renderDescription(source: string) {
  return md.render(prepare(source));
}
