from datetime import UTC

from app.application.errors import ContractError
from app.application.ports.availability import AvailabilityWriteRepository
from app.application.schemas.api.generated import (
    AvailabilityMutationResponse,
    AvailabilityPutRequest,
    PlanImpact,
    WeeklySlot,
)
from app.domain.availability import AvailabilitySlot, ordered_daily_slots


def _validated_slots[Slot: AvailabilitySlot](slots: list[Slot], field: str) -> list[Slot]:
    try:
        return ordered_daily_slots(slots)
    except ValueError as error:
        raise ContractError("INVALID_INPUT", str(error), details={"field": field}) from None


class AvailabilityWriteService:
    def __init__(self, availability: AvailabilityWriteRepository) -> None:
        self.availability = availability

    async def replace(
        self, token_hash: bytes, csrf_token: str | None, payload: AvailabilityPutRequest
    ) -> AvailabilityMutationResponse:
        try:
            planning_start_at = payload.planning_start_at.astimezone(UTC)
        except OverflowError:
            raise ContractError(
                "INVALID_INPUT", "规划起点超出支持的范围。", details={"field": "planningStartAt"}
            ) from None

        weekly_by_day: dict[int, list[WeeklySlot]] = {}
        for slot in payload.weekly_slots:
            weekly_by_day.setdefault(slot.weekday, []).append(slot)
        weekly_slots: list[WeeklySlot] = []
        for weekday, slots in sorted(weekly_by_day.items()):
            weekly_slots.extend(_validated_slots(slots, f"weeklySlots.weekday[{weekday}]"))

        date_overrides = []
        previous_date = None
        for override in sorted(payload.date_overrides, key=lambda item: item.date):
            if override.date == previous_date:
                raise ContractError(
                    "INVALID_INPUT",
                    "同一日期只能有一项覆盖设置。",
                    details={"field": "dateOverrides", "date": override.date.isoformat()},
                )
            previous_date = override.date
            minutes = override.daily_limit_minutes
            date_overrides.append(
                override.model_copy(
                    update={
                        "slots": _validated_slots(
                            override.slots, f"dateOverrides[{override.date}].slots"
                        ),
                        "daily_limit_minutes": minutes if isinstance(minutes, int) else None,
                    }
                )
            )

        normalized = payload.model_copy(
            update={
                "planning_start_at": planning_start_at,
                "weekly_slots": weekly_slots,
                "date_overrides": date_overrides,
            }
        )
        availability, input_revision = await self.availability.replace_availability(
            token_hash, csrf_token, normalized
        )
        # Published plans have no persistence yet, so there are no active tasks to review.
        return AvailabilityMutationResponse(
            availability=availability,
            input_revision=input_revision,
            plan_impact=PlanImpact(review_suggested=False, affected_task_keys=[], reasons=[]),
        )
