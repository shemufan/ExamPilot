import re
from collections import Counter, defaultdict
from math import log1p
from unicodedata import normalize

SEARCH_RESULT_LIMIT = 30
_COSINE_THRESHOLD = 0.65
_RRF_K = 60
_HAN_RUN = re.compile(r"([\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0003134f]+)")
_WORD = re.compile(r"\w+(?:[.-]\w+)*")


def _term_counts(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for index, part in enumerate(_HAN_RUN.split(normalize("NFKC", text).casefold())):
        if index % 2 == 0:
            counts.update(_WORD.findall(part))
        elif len(part) == 1:
            counts[part] += 1
        else:
            counts.update(part[start : start + 2] for start in range(len(part) - 1))
    return counts


def _bm25_ranking(query: str, chunks: list[tuple[str, str, float | None]]) -> list[str]:
    terms = sorted(_term_counts(query))
    if not terms or not chunks:
        return []

    frequencies: Counter[str] = Counter()
    matches: list[tuple[str, int, dict[str, int]]] = []
    total_length = 0
    for chunk_id, text, _ in chunks:
        counts = _term_counts(text)
        length = counts.total()
        total_length += length
        found = {term: counts[term] for term in terms if term in counts}
        if found:
            frequencies.update(found.keys())
            matches.append((chunk_id, length, found))
    if not matches:
        return []

    average_length = total_length / len(chunks)
    weights = {
        term: log1p((len(chunks) - count + 0.5) / (count + 0.5))
        for term, count in frequencies.items()
    }
    k1, b = 1.2, 0.75
    scores = []
    for chunk_id, length, found in matches:
        length_factor = k1 * (1 - b + b * length / average_length)
        score = sum(
            weights[term] * count * (k1 + 1) / (count + length_factor)
            for term, count in found.items()
        )
        scores.append((chunk_id, score))
    return [
        chunk_id
        for chunk_id, _ in sorted(scores, key=lambda hit: (-hit[1], hit[0]))[:SEARCH_RESULT_LIMIT]
    ]


def rank_material_chunks(
    query: str, chunks: list[tuple[str, str, float | None]]
) -> list[tuple[str, float]]:
    lexical = _bm25_ranking(query, chunks)
    semantic = sorted(
        (
            (chunk_id, score)
            for chunk_id, _, score in chunks
            if score is not None and score >= _COSINE_THRESHOLD
        ),
        key=lambda hit: (-hit[1], hit[0]),
    )[:SEARCH_RESULT_LIMIT]
    fused: defaultdict[str, float] = defaultdict(float)
    for ranking in (lexical, [chunk_id for chunk_id, _ in semantic]):
        for rank, chunk_id in enumerate(ranking, start=1):
            fused[chunk_id] += (_RRF_K + 1) / (2 * (_RRF_K + rank))
    return sorted(fused.items(), key=lambda hit: (-hit[1], hit[0]))[:SEARCH_RESULT_LIMIT]
