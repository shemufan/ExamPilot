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
  let recovering = false;
  function reloadPdf() {
    recovering = false;
    retry.value++;
  }
  function failed() {
    if (recovering) {
      state.value = "failed";
      return;
    }
    recovering = true;
    retry.value++;
  }
  watch(
    url,
    () => {
      recovering = false;
    },
    { flush: "sync" },
  );
  const rendered = shallowRef<HTMLElement>();
  watch(
    [url, retry],
    async ([source], _, cleanup) => {
      documentRef.value = undefined;
      state.value = "loading";
      if (!source) return;
      let active = true;
      const controller = new AbortController();
      const timeout = window.setTimeout(abandon, 30000);
      function abandon() {
        if (!active) return;
        active = false;
        controller.abort();
        failed();
      }
      let task: ReturnType<typeof import("pdfjs-dist").getDocument> | undefined;
      cleanup(() => {
        active = false;
        clearTimeout(timeout);
        controller.abort();
        void task?.destroy().catch(() => undefined);
      });
      try {
        // Uploads are capped at 20 MiB. One authenticated read keeps later pages
        // independent of range requests and expired or intermittent connections.
        const [pdf, data] = await Promise.all([
          import("pdfjs-dist"),
          fetch(source, {
            credentials: "same-origin",
            signal: controller.signal,
          }).then((response) => {
            if (response.status !== 200) throw new Error("Incomplete PDF");
            return response.arrayBuffer();
          }),
        ]);
        if (!active) return;
        pdf.GlobalWorkerOptions.workerSrc = workerSrc;
        task = pdf.getDocument({
          data,
          cMapUrl: assets + "cmaps/",
          cMapPacked: true,
          standardFontDataUrl: assets + "standard_fonts/",
          wasmUrl: assets + "wasm/",
          iccUrl: assets + "iccs/",
        });
        const doc = await task.promise;
        if (active) documentRef.value = doc;
      } catch {
        if (active) failed();
      } finally {
        clearTimeout(timeout);
      }
    },
    { immediate: true },
  );
  watch(
    host,
    (el, _, cleanup) => {
      width.value = el?.clientWidth ?? 0;
      if (!el) return;
      let timer: number | undefined;
      const observer = new ResizeObserver(() => {
        const next = el.clientWidth;
        if (!next || next === width.value) return;
        clearTimeout(timer);
        timer = window.setTimeout(() => {
          if (el.clientWidth) width.value = el.clientWidth;
        }, 90);
      });
      observer.observe(el);
      cleanup(() => {
        clearTimeout(timer);
        observer.disconnect();
      });
    },
    { flush: "post" },
  );
  watch(
    [documentRef, host, page, width, zoom],
    async ([doc, el, number, size, factor], _, cleanup) => {
      const previous = rendered.value;
      const samePage =
        !!doc &&
        previous?.parentElement === el &&
        previous?.dataset.page === String(number);
      if (!samePage) {
        rendered.value = undefined;
        el?.replaceChildren();
      }
      if (!el || !doc || !size) return;
      let active = true;
      let sheet: Awaited<ReturnType<PDFDocumentProxy["getPage"]>> | undefined;
      let paint: RenderTask | undefined;
      let text: TextLayer | undefined;
      const timer = window.setTimeout(() => {
        if (!active) return;
        active = false;
        paint?.cancel();
        failed();
      }, 20000);
      let textTimer: number | undefined;
      cleanup(() => {
        active = false;
        clearTimeout(timer);
        clearTimeout(textTimer);
        paint?.cancel();
        text?.cancel();
        sheet?.cleanup();
      });
      if (!samePage) {
        state.value = "loading";
        el.scrollTo(0, 0);
      }
      try {
        const pdf = await import("pdfjs-dist");
        if (!active) return;
        sheet = await doc.getPage(number);
        if (!active) return;
        const viewport = sheet.getViewport({
          scale:
            factor < 0
              ? Math.min(
                  size / sheet.getViewport({ scale: 1 }).width,
                  Math.max(260, window.innerHeight - 300) /
                    sheet.getViewport({ scale: 1 }).height,
                )
              : (size * factor) / sheet.getViewport({ scale: 1 }).width,
        });
        const ratio = Math.min(
          Math.max(1.5, window.devicePixelRatio),
          Math.sqrt(12_000_000 / (viewport.width * viewport.height)),
          8192 / Math.max(viewport.width, viewport.height),
        );
        const surface = document.createElement("div");
        surface.className = "pdf-surface";
        surface.dataset.page = String(number);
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
        clearTimeout(timer);
        recovering = false;
        el.replaceChildren(surface);
        rendered.value = undefined;
        state.value = "ready";
        try {
          text = new pdf.TextLayer({
            container: layer,
            viewport,
            textContentSource: sheet.streamTextContent(),
          });
          textTimer = window.setTimeout(() => text?.cancel(), 8000);
          await text.render();
          if (!active) return;
          rendered.value = surface;
          if (!layer.textContent?.trim()) state.value = "image";
        } catch {
          if (active) {
            rendered.value = surface;
            state.value = "image";
          }
        }
      } catch {
        if (active) failed();
      } finally {
        clearTimeout(timer);
        clearTimeout(textTimer);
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
  return { state, rendered, reloadPdf };
}
