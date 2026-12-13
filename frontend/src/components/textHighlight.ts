export interface HighlightSegment {
  text: string;
  match: boolean;
  relevantSentence?: boolean;
}

const CJK_SPLITTERS =
  /(?:请问|请帮我|帮我|请解释|解释一下|介绍一下|什么叫做|什么叫|什么是|是什么|是什么意思|有什么用|有哪些|有什么|有没有|怎么理解|如何理解|为什么|为何|哪些|什么|如何|怎么|能否|可以|一下|关于|对比|区别|还是|以及|并且|或者|与|和|及|跟|或|由|的|是|有|在|中|对|把|被|吗|呢|呀|吧|啊)+/g;

const CJK_STOP_CHARS = new Set(
  "的是有在了和与中对为一个这那什么哪些怎如何请问能否吗呢呀吧啊把被由及跟或",
);

const SENTENCE_BREAKS = /[^。！？!?;；\n]+[。！？!?;；\n]*/g;

function extractPrimaryTerms(raw: string): {
  exactTerms: string[];
  cjkParts: string[];
} {
  const trimmed = raw.trim();
  if (!trimmed) return { exactTerms: [], cjkParts: [] };

  const terms = new Set<string>();
  const cjkParts = new Set<string>();
  const matches = trimmed.match(/[A-Za-z0-9][A-Za-z0-9_.-]*|[\u3400-\u9fff]+/g);
  if (!matches) return { exactTerms: [], cjkParts: [] };

  for (const token of matches) {
    if (/^[A-Za-z0-9]/.test(token)) {
      if (token.length >= 2 || trimmed.length === 1) terms.add(token);
      continue;
    }
    if (token.length === 1) {
      if (trimmed.length === 1) terms.add(token);
      continue;
    }
    terms.add(token);
    for (const part of token.split(CJK_SPLITTERS)) {
      const piece = part.trim();
      if (piece.length >= 2) {
        terms.add(piece);
        cjkParts.add(piece);
      }
    }
  }

  return {
    exactTerms: Array.from(terms).sort((a, b) => b.length - a.length),
    cjkParts: Array.from(cjkParts).sort((a, b) => b.length - a.length),
  };
}

function addFallbackSubterms(
  cjkParts: string[],
  lowerText: string,
  terms: Set<string>,
) {
  for (const part of cjkParts) {
    if (part.length < 4 || lowerText.includes(part.toLocaleLowerCase())) {
      continue;
    }
    const covered = new Array<boolean>(part.length).fill(false);
    for (let size = Math.min(4, part.length - 1); size >= 2; size--) {
      for (let start = 0; start <= part.length - size; start++) {
        if (covered.slice(start, start + size).some(Boolean)) continue;
        const sub = part.slice(start, start + size);
        if ([...sub].some((ch) => CJK_STOP_CHARS.has(ch))) continue;
        if (lowerText.includes(sub.toLocaleLowerCase())) {
          terms.add(sub);
          for (let i = start; i < start + size; i++) covered[i] = true;
        }
      }
    }
  }
}

export function extractQueryTermsForText(raw: string, text: string): string[] {
  const { exactTerms, cjkParts } = extractPrimaryTerms(raw);
  if (!exactTerms.length) return [];
  const lowerText = text.toLocaleLowerCase();
  const terms = new Set<string>(exactTerms);
  addFallbackSubterms(cjkParts, lowerText, terms);
  return Array.from(terms).sort((a, b) => b.length - a.length);
}

function collectRanges(
  text: string,
  terms: readonly string[],
  caseInsensitive: boolean,
): Array<{ start: number; end: number }> {
  const haystack = caseInsensitive ? text.toLocaleLowerCase() : text;
  const ranges: Array<{ start: number; end: number }> = [];
  for (const term of terms) {
    const needle = caseInsensitive ? term.toLocaleLowerCase() : term;
    if (!needle) continue;
    let from = 0;
    while (from < text.length) {
      const start = haystack.indexOf(needle, from);
      if (start < 0) break;
      ranges.push({ start, end: start + term.length });
      from = start + Math.max(1, term.length);
    }
  }
  ranges.sort((a, b) => a.start - b.start || b.end - a.end);
  const merged: Array<{ start: number; end: number }> = [];
  for (const range of ranges) {
    const previous = merged.at(-1);
    if (previous && range.start <= previous.end) {
      previous.end = Math.max(previous.end, range.end);
    } else {
      merged.push({ ...range });
    }
  }
  return merged;
}

function splitSentenceSpans(
  text: string,
): Array<{ start: number; end: number }> {
  const spans: Array<{ start: number; end: number }> = [];
  for (const match of text.matchAll(SENTENCE_BREAKS)) {
    if (match.index === undefined || !match[0]) continue;
    spans.push({ start: match.index, end: match.index + match[0].length });
  }
  return spans.length ? spans : [{ start: 0, end: text.length }];
}

export function buildHighlightSegments(
  text: string,
  options: { query?: string; phrases?: readonly string[] },
): HighlightSegment[] {
  if (!text) return [{ text: "", match: false }];

  const ranges =
    options.phrases !== undefined
      ? collectRanges(
          text,
          Array.from(
            new Set(options.phrases.map((item) => item.trim()).filter(Boolean)),
          ).sort((a, b) => b.length - a.length),
          false,
        )
      : options.query
        ? collectRanges(
            text,
            extractQueryTermsForText(options.query, text),
            true,
          )
        : [];

  if (!ranges.length) return [{ text, match: false }];

  // In query search mode, subtly distinguish matched sentences inside multi-sentence chunks.
  const sentences =
    options.phrases === undefined ? splitSentenceSpans(text) : [];
  const matchedSentenceIndices = new Set<number>();
  if (sentences.length >= 2) {
    sentences.forEach((span, idx) => {
      if (
        ranges.some((range) => range.start < span.end && range.end > span.start)
      ) {
        matchedSentenceIndices.add(idx);
      }
    });
  }
  const useSentenceTint =
    sentences.length >= 2 &&
    matchedSentenceIndices.size > 0 &&
    matchedSentenceIndices.size < sentences.length;

  if (!useSentenceTint) {
    const result: HighlightSegment[] = [];
    let cursor = 0;
    for (const range of ranges) {
      if (range.start > cursor) {
        result.push({ text: text.slice(cursor, range.start), match: false });
      }
      result.push({ text: text.slice(range.start, range.end), match: true });
      cursor = range.end;
    }
    if (cursor < text.length) {
      result.push({ text: text.slice(cursor), match: false });
    }
    return result;
  }

  const result: HighlightSegment[] = [];
  sentences.forEach((span, idx) => {
    const relevantSentence = matchedSentenceIndices.has(idx);
    const localRanges = ranges
      .filter((r) => r.start < span.end && r.end > span.start)
      .map((r) => ({
        start: Math.max(r.start, span.start),
        end: Math.min(r.end, span.end),
      }));
    let cursor = span.start;
    for (const range of localRanges) {
      if (range.start > cursor) {
        result.push({
          text: text.slice(cursor, range.start),
          match: false,
          relevantSentence,
        });
      }
      result.push({
        text: text.slice(range.start, range.end),
        match: true,
        relevantSentence,
      });
      cursor = range.end;
    }
    if (cursor < span.end) {
      result.push({
        text: text.slice(cursor, span.end),
        match: false,
        relevantSentence,
      });
    }
  });
  return result;
}
