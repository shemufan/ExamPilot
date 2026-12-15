export interface Region {
  page: number;
  x: number;
  y: number;
  width: number;
  height: number;
}
type Point = { x: number; y: number };
export function normalizedRegion(page: number, a: Point, b: Point): Region {
  const clamp = (n: number) => Math.max(0, Math.min(1, n));
  const x = clamp(Math.min(a.x, b.x)),
    y = clamp(Math.min(a.y, b.y));
  return {
    page,
    x,
    y,
    width: clamp(Math.max(a.x, b.x)) - x,
    height: clamp(Math.max(a.y, b.y)) - y,
  };
}
export function regionStyle(box: Region) {
  return {
    left: box.x * 100 + "%",
    top: box.y * 100 + "%",
    width: box.width * 100 + "%",
    height: box.height * 100 + "%",
  };
}
// Measure individual PDF.js glyph ranges so a partial line does not include its neighbours.
export function regionText(surface: HTMLElement, box: Region) {
  const rect = surface.getBoundingClientRect();
  const left = rect.left + box.x * rect.width,
    right = left + box.width * rect.width;
  const top = rect.top + box.y * rect.height,
    bottom = top + box.height * rect.height;
  const range = document.createRange();
  const pieces: string[] = [];
  for (const span of surface.querySelectorAll(".pdf-selection span")) {
    const node = span.firstChild;
    if (!node || node.nodeType !== Node.TEXT_NODE) continue;
    const bounds = span.getBoundingClientRect();
    if (
      bounds.right < left ||
      bounds.left > right ||
      bounds.bottom < top ||
      bounds.top > bottom
    )
      continue;
    let i = 0,
      part = "";
    for (const char of node.textContent ?? "") {
      range.setStart(node, i);
      i += char.length;
      range.setEnd(node, i);
      const r = range.getBoundingClientRect();
      const cx = (r.left + r.right) / 2,
        cy = (r.top + r.bottom) / 2;
      if (cx >= left && cx <= right && cy >= top && cy <= bottom) part += char;
    }
    if (part.trim()) pieces.push(part.trim());
  }
  return pieces.join(" ").trim();
}
