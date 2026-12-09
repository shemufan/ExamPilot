"""Pure structural validation shared by generated HTTP types and internal DTOs."""

from collections.abc import Hashable
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def canonical_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def whole_second(value: datetime) -> datetime:
    if value.microsecond:
        raise ValueError("Timestamp precision must be whole seconds")
    return value


def whole_minute(value: datetime) -> datetime:
    if value.second or value.microsecond:
        raise ValueError("Timestamp must be aligned to a whole minute")
    return value


def iana_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown IANA timezone") from None
    return value


def unique_items[Item: Hashable](values: list[Item]) -> list[Item]:
    if len(set(values)) != len(values):
        raise ValueError("Duplicate items are not allowed")
    return values
