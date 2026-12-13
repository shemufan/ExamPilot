import { ref, shallowRef, watch, type Ref } from "vue";
import type { PDFDocumentProxy, RenderTask, TextLayer } from "pdfjs-dist";
import workerSrc from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { findQuoteRange } from "./quoteRange";

const assets = import.meta.env.DEV
  ? "/node_modules/pdfjs-dist/"
  : "/pdf-assets/";

function locate(layer: HTMLElement, quote: string) {
  const spans = Array.from(layer.querySelectorAll("span")).filter(
    (s) => s.firstChild?.nodeType === Node.TEXT_NODE,
  );
  const match = findQuoteRange(spans.map((s) => s.textContent).join(""), quote);
  if (!match) return null;
  const range = document.createRange();
  let offset = 0;
  for (const span of spans) {
    const node = span.firstChild!;
    const end = offset + (node.textContent?.length ?? 0);
    if (offset <= match.start && match.start < end)
      range.setStart(node, match.start - offset);
    if (match.end <= end) {
      range.setEnd(node, match.end - offset);
      return range;
    }
    offset = end;
  }
  return null;
}

export function usePdfPage(
  host: Ref<HTMLElement | null>,
  url: () => string,
  page: Ref<number>,
  zoom: () => number,
  quote: () => string,
) {
  const documentRef = shallowRef<PDFDocumentProxy>();
  const width = ref(0);
  const state = ref<"loading" | "ready" | "image" | "failed">("loading");
  const retry = ref(0);
  const rendered = shallowRef<HTMLElement>();
  watch(
    [url, retry],
    async ([source], _, cleanup) => {
      documentRef.value = undefined;
      state.value = "loading";
      if (!source) return;
      let active = true;
      let task: ReturnType<typeof import("pdfjs-dist").getDocument> | undefined;
      cleanup(() => {
        active = false;
        void task?.destroy();
      });
      try {
        const pdf = await import("pdfjs-dist");
        if (!active) return;
        pdf.GlobalWorkerOptions.workerSrc = workerSrc;
        task = pdf.getDocument({
          url: source,
          cMapUrl: assets + "cmaps/",
          cMapPacked: true,
          standardFontDataUrl: assets + "standard_fonts/",
          wasmUrl: assets + "wasm/",
          iccUrl: assets + "iccs/",
        });
        const doc = await task.promise;
        if (active) documentRef.value = doc;
      } catch {
        if (active) state.value = "failed";
      }
    },
    { immediate: true },
  );
  watch(
    host,
    (el, _, cleanup) => {
      width.value = el?.clientWidth ?? 0;
      if (!el) return;
      const observer = new ResizeObserver(() => {
        width.value = el.clientWidth;
      });
      observer.observe(el);
      cleanup(() => observer.disconnect());
    },
    { flush: "post" },
  );
  watch(
    [documentRef, host, page, width, zoom],
    async ([doc, el, number, size, factor], _, cleanup) => {
      rendered.value = undefined;
      if (!el || !doc || !size) return;
      let active = true;
      let sheet: Awaited<ReturnType<PDFDocumentProxy["getPage"]>> | undefined;
      let paint: RenderTask | undefined;
      let text: TextLayer | undefined;
      cleanup(() => {
        active = false;
        paint?.cancel();
        text?.cancel();
        sheet?.cleanup();
        el.replaceChildren();
      });
      state.value = "loading";
      el.scrollTo(0, 0);
      try {
        const pdf = await import("pdfjs-dist");
        if (!active) return;
        sheet = await doc.getPage(number);
        if (!active) return;
        const viewport = sheet.getViewport({
          scale: (size * factor) / sheet.getViewport({ scale: 1 }).width,
        });
        const ratio = Math.min(
          Math.max(1.5, window.devicePixelRatio),
          Math.sqrt(12_000_000 / (viewport.width * viewport.height)),
          8192 / Math.max(viewport.width, viewport.height),
        );
        const surface = document.createElement("div");
        surface.className = "pdf-surface";
        surface.style.width = viewport.width + "px";
        surface.style.height = viewport.height + "px";
        surface.style.setProperty(
          "--total-scale-factor",
          String(viewport.scale * sheet.userUnit),
        );
        const canvas = document.createElement("canvas");
        canvas.width = Math.ceil(viewport.width * ratio);
        canvas.height = Math.ceil(viewport.height * ratio);
        canvas.setAttribute("aria-label", "PDF 原页 · 第 " + number + " 页");
        const layer = document.createElement("div");
        layer.className = "pdf-selection";
        surface.append(canvas, layer);
        paint = sheet.render({
          canvas,
          viewport,
          transform: [ratio, 0, 0, ratio, 0, 0],
        });
        await paint.promise;
        if (!active) return;
        el.replaceChildren(surface);
        state.value = "ready";
        try {
          text = new pdf.TextLayer({
            container: layer,
            viewport,
            textContentSource: sheet.streamTextContent(),
          });
          await text.render();
          if (!active) return;
          rendered.value = surface;
          if (!layer.textContent?.trim()) state.value = "image";
        } catch {
          if (active) state.value = "image";
        }
      } catch {
        if (active) state.value = "failed";
      }
    },
    { flush: "post" },
  );

  function mark() {
    const surface = rendered.value;
    if (!surface) return;
    surface.querySelectorAll(".pdf-highlight").forEach((node) => node.remove());
    const value = quote();
    if (!value) return;
    const range = locate(surface.querySelector(".pdf-selection")!, value);
    if (!range) return;
    const box = surface.getBoundingClientRect();
    for (const rect of range.getClientRects()) {
      const marker = document.createElement("i");
      marker.className = "pdf-highlight";
      Object.assign(marker.style, {
        left: rect.left - box.left + "px",
        top: rect.top - box.top + "px",
        width: rect.width + "px",
        height: rect.height + "px",
      });
      surface.append(marker);
    }
  }
  watch([rendered, quote], mark, { flush: "post" });
  return { state, rendered, reloadPdf: () => retry.value++ };
}
