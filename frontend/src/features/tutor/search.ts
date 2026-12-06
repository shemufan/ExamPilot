import type { components } from "../../types/api.generated";

type Schema = components["schemas"];

const CHINESE_STOP_PATTERN =
  /什么|怎么|如何|为什么|请问|一下|是否|可以|哪些|有什么|作用|意思|含义|定义|原理|是什么|的是|呢|吗|的|是|和|与|在|中|对|把/g;

export function extractSearchTerms(query: string): string[] {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return [];
  const terms = new Set<string>();

  for (const token of normalized.match(/[a-z0-9][a-z0-9-]{1,}/g) ?? []) {
    terms.add(token);
  }

  for (const run of normalized.match(/[\u3400-\u9fff]{2,}/g) ?? []) {
    const cleanedSegments = run
      .split(CHINESE_STOP_PATTERN)
      .filter((segment) => segment.length >= 2);
    const candidates = cleanedSegments.length ? cleanedSegments : [run];
    for (const segment of candidates) {
      terms.add(segment);
      if (segment.length >= 3) {
        for (let index = 0; index <= segment.length - 2; index++) {
          terms.add(segment.slice(index, index + 2));
        }
      }
    }
  }

  return Array.from(terms).sort((a, b) => b.length - a.length);
}

export function findEvidenceMatch(
  entries: { item: Schema["Material"]; pages: Schema["MaterialPage"][] }[],
  query: string,
) {
  const terms = extractSearchTerms(query);
  if (!terms.length) return null;
  let best: {
    item: Schema["Material"];
    page: Schema["MaterialPage"];
    score: number;
  } | null = null;

  for (const { item, pages } of entries) {
    for (const page of pages) {
      const text = page.text?.toLowerCase();
      if (!text) continue;
      let score = 0;
      for (const term of terms) {
        if (text.includes(term)) score += term.length;
      }
      if (score > 0 && (!best || score > best.score)) {
        best = { item, page, score };
      }
    }
  }
  return best ? { item: best.item, page: best.page } : null;
}
