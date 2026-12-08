from decimal import ROUND_HALF_UP, Decimal


def percentage(correct: int, count: int) -> float | None:
    if count == 0:
        return None
    return float((Decimal(correct * 100) / count).quantize(Decimal("0.01"), ROUND_HALF_UP))


def allocate_questions(point_ids: list[str], count: int) -> dict[str, int]:
    """Allocate the entire paper in stable order before splitting model batches."""
    selected = point_ids[:count]
    if not selected:
        return {}
    minimum, extra = divmod(count, len(selected))
    return {point_id: minimum + (index < extra) for index, point_id in enumerate(selected)}
