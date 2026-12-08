import json
from hashlib import sha256
from unicodedata import normalize


def knowledge_key(title: str, chapter: str) -> str:
    fields = [" ".join(normalize("NFKC", value).casefold().split()) for value in (title, chapter)]
    return sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()
