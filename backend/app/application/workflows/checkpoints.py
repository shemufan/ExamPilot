import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha256

from app.application.ports import ContractError
from app.application.schemas.internal import Checkpoint
from app.domain.contract_types import JobStage, JsonDetails

from .capabilities import StagePayload, StagePayloadStore
from .common import WorkflowContext, WorkflowIssue, strict_dto


def _input_hash(run: WorkflowContext, stage: JobStage, inputs: JsonDetails) -> str:
    payload = {
        "format_version": 1,
        "kind": run.ctx.kind,
        "stage": stage,
        "input_revision": run.ctx.input_revision,
        "schema_version": run.ctx.schema_version,
        "inputs": inputs,
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


async def _read_checkpoint(
    run: WorkflowContext, stage: JobStage, input_hash: str
) -> Checkpoint | None:
    await run.check_job()
    value = await run.ports.checkpoints.load_checkpoint(run.ctx, stage, input_hash)
    await run.check_job()
    if value is None:
        return None
    try:
        checkpoint = strict_dto(value, Checkpoint)
    except ContractError:
        return None
    if checkpoint.stage != stage or checkpoint.input_hash != input_hash:
        return None
    if checkpoint.generation > run.ctx.generation:
        raise WorkflowIssue("INPUT_CHANGED", "检查点属于更新的执行代次。")
    return checkpoint


async def checkpointed[Payload: StagePayload](
    run: WorkflowContext,
    stage: JobStage,
    inputs: JsonDetails,
    *,
    operation: Callable[[], Awaitable[object]],
    validate: Callable[[object], Payload],
    validate_restored: Callable[[Payload], None] | None = None,
    legacy_load: Callable[[], Awaitable[object]] | None = None,
) -> Payload:
    store = run.ports.checkpoints
    payload_store = store if isinstance(store, StagePayloadStore) else None
    input_hash = _input_hash(run, stage, inputs)
    if payload_store is not None or legacy_load is not None:
        checkpoint = await _read_checkpoint(run, stage, input_hash)
        if checkpoint is not None:
            raw = (
                await payload_store.load_stage_payload(run.ctx, checkpoint)
                if payload_store is not None
                else await legacy_load()
            )
            await run.check_job()
            try:
                restored = validate(raw)
                if validate_restored is not None:
                    validate_restored(restored)
            except ContractError:
                # Invalid cached data is not a published result; the live operation can rebuild it.
                pass
            else:
                return restored

    await run.check_job()
    raw = await operation()
    await run.check_job()
    result = validate(raw)
    if payload_store is not None:
        reference = await payload_store.store_stage_payload(run.ctx, stage, input_hash, result)
        await run.check_job()
        if not isinstance(reference, str) or not reference.strip():
            raise WorkflowIssue("INTERNAL_ERROR", "检查点载荷缺少有效的后端引用。")
        await store.save_checkpoint(
            run.ctx,
            Checkpoint(
                stage=stage,
                input_hash=input_hash,
                payload_ref=reference,
                completed_at=datetime.now(UTC).replace(microsecond=0),
                generation=run.ctx.generation,
            ),
        )
    return result
