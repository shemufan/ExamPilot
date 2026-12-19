"""Pure cleanup for learner-facing answer text."""

import re
from collections.abc import Collection

_CITATION_LABEL = (
    r"(?:(?:根据|依据|据|见|参见|参考|引用)\s*)?"
    r"(?:来源|出处|资料片段|课程片段|片段|引用|参考|资料|"
    r"chunk[_ ]?id|source[_ ]?chunk[_ ]?ids?)"
)
_LABEL_WITH_INDEX = rf"{_CITATION_LABEL}(?:\s*\d+\s*号?)?"
_BRACKETED = re.compile(r"[\(\[【（<][^()\[\]【】（）<>]{0,120}[\)\]】）>]")
_EMPTY_BRACKET = re.compile(r"[\(\[【（<]\s*[\)\]】）>]")
_SENTENCE_BREAK = re.compile(r"[。！？!?；;\n]")
_LABEL_NOISE = re.compile(r"[\s,，、;；:：=·\-—/|]+")


def strip_internal_chunk_ids(text: str, chunk_ids: Collection[str]) -> str:
    """Remove leaked internal evidence identifiers while keeping readable prose."""
    ids = sorted({chunk_id for chunk_id in chunk_ids if chunk_id}, key=len, reverse=True)
    if not ids:
        return text
    id_pattern = "|".join(re.escape(chunk_id) for chunk_id in ids)
    id_re = re.compile(id_pattern, re.IGNORECASE)
    if not id_re.search(text):
        return text

    def drop_bracket(match: re.Match[str]) -> str:
        inner = match.group(0)
        content = inner[1:-1]
        if not id_re.search(content) or _SENTENCE_BREAK.search(content):
            return inner
        remainder = id_re.sub("", content)
        remainder = re.sub(_LABEL_WITH_INDEX, "", remainder, flags=re.IGNORECASE)
        remainder = _LABEL_NOISE.sub("", remainder)
        return "" if not remainder else inner

    cleaned = _BRACKETED.sub(drop_bracket, text)
    cleaned = re.sub(
        rf"{_LABEL_WITH_INDEX}\s*[:：=]?\s*(?:{id_pattern})"
        rf"(?:\s*[、,/|]\s*(?:{id_pattern}))*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = id_re.sub("", cleaned)
    cleaned = _EMPTY_BRACKET.sub("", cleaned)
    cleaned = re.sub(r"[ \t]+([，。；：、,.;:!?！？])", r"\1", cleaned)
    cleaned = re.sub(r"[，、；;,:：]+(?=[。.!?！？])", "", cleaned)
    cleaned = re.sub(r"(^|\n)[ \t]*[，、；;,:：]+[ \t]*", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n[ \t]+", "\n", cleaned)
    return cleaned.strip()
