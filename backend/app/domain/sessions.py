import re
from hashlib import sha256
from hmac import compare_digest

_SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def is_session_token(value: str) -> bool:
    return _SESSION_TOKEN.fullmatch(value) is not None


def hash_session_token(token: str) -> bytes:
    return sha256(token.encode("ascii")).digest()


def matches_csrf_token(expected: str, supplied: str | None) -> bool:
    return supplied is not None and compare_digest(expected.encode("ascii"), supplied.encode())
