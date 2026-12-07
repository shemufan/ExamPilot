from collections.abc import Iterable
from typing import Protocol


class AvailabilitySlot(Protocol):
    start: str
    end: str


def ordered_daily_slots[Slot: AvailabilitySlot](slots: Iterable[Slot]) -> list[Slot]:
    """Normalize and check a day's validated HH:mm ranges."""
    ordered = sorted(slots, key=lambda slot: (slot.start, slot.end))
    if len(ordered) > 12:
        raise ValueError("每天最多设置 12 个可用时段。")

    previous_end = ""
    for slot in ordered:
        if slot.start >= slot.end:
            raise ValueError("时段结束时间须晚于开始时间，跨午夜的时段请拆成两天。")
        if slot.start < previous_end:
            raise ValueError("同一天的可用时段不能重叠。")
        previous_end = slot.end
    return ordered
