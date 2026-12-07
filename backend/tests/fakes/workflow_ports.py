from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from unittest.mock import create_autospec

from backend.tests.fakes.agent_ports import FakeModelPort, FakeReadTools

from app.application.ports import (
    CheckpointPort,
    ContractError,
    DataPort,
    PublicationPort,
    SchedulerPort,
)
from app.application.schemas.internal import (
    Checkpoint,
    JobContext,
    ModelResponse,
    ModelUsage,
    SearchResult,
)


class SequenceModel(FakeModelPort):
    def __init__(self, responses):
        super().__init__(RuntimeError("Unexpected model call"))
        self.responses = deque(responses)

    async def generate_structured(self, ctx, request):
        self.response = self.responses.popleft()
        return await super().generate_structured(ctx, request)


def model_response(output):
    return ModelResponse(
        model_id="fake",
        output=output,
        usage=ModelUsage(input_tokens=0, output_tokens=0),
        latency_ms=0,
        cost_micros=0,
    )


def checkpoint_port():
    port = create_autospec(CheckpointPort, instance=True, spec_set=True)
    port.check_job.return_value = None
    port.load_checkpoint.return_value = None
    port.save_checkpoint.return_value = None
    return port


@dataclass
class FakeCheckpointStore:
    active_generation: int = 1
    revoked: bool = False
    checkpoints: dict = field(default_factory=dict)
    payloads: dict = field(default_factory=dict)
    events: list[str] = field(default_factory=list)
    on_checkpoint_hit: Callable[[], None] | None = None

    def assert_live(self, ctx):
        if self.revoked:
            raise ContractError("MODEL_CONSENT_REVOKED", "授权已撤销。")
        if ctx.generation != self.active_generation:
            raise ContractError("INPUT_CHANGED", "执行代次已更换。")

    async def check_job(self, ctx):
        self.events.append("check")
        self.assert_live(ctx)

    async def load_checkpoint(self, ctx, stage, input_hash):
        self.events.append("load_checkpoint")
        self.assert_live(ctx)
        checkpoint = self.checkpoints.get((ctx.user_id, ctx.job_id, stage, input_hash))
        if checkpoint is not None and self.on_checkpoint_hit is not None:
            self.on_checkpoint_hit()
        return checkpoint

    async def save_checkpoint(self, ctx, checkpoint: Checkpoint):
        self.events.append("save_checkpoint")
        self.assert_live(ctx)
        self.checkpoints[(ctx.user_id, ctx.job_id, checkpoint.stage, checkpoint.input_hash)] = (
            checkpoint
        )

    async def store_stage_payload(self, ctx, stage, input_hash, payload):
        self.events.append("store_payload")
        self.assert_live(ctx)
        ref = f"ref_{stage}_{input_hash}"
        self.payloads[(ctx.user_id, ctx.job_id, ref)] = payload.model_copy(deep=True)
        return ref

    async def load_stage_payload(self, ctx, checkpoint):
        self.events.append("load_payload")
        self.assert_live(ctx)
        return self.payloads.get((ctx.user_id, ctx.job_id, checkpoint.payload_ref))


@dataclass
class FakeWorkflowPorts:
    data: DataPort = field(
        default_factory=lambda: create_autospec(DataPort, instance=True, spec_set=True)
    )
    tools: FakeReadTools = field(
        default_factory=lambda: FakeReadTools(SearchResult(items=[], total=0))
    )
    model: FakeModelPort = field(
        default_factory=lambda: FakeModelPort(RuntimeError("Unexpected model call"))
    )
    scheduler: SchedulerPort = field(
        default_factory=lambda: create_autospec(SchedulerPort, instance=True, spec_set=True)
    )
    publication: PublicationPort = field(
        default_factory=lambda: create_autospec(PublicationPort, instance=True, spec_set=True)
    )
    checkpoints: CheckpointPort = field(default_factory=checkpoint_port)


def job_context(kind, **changes):
    defaults = {
        "job_id": "job_01",
        "user_id": "user_01",
        "kind": kind,
        "allowed_course_ids": ["course_01"],
        "allowed_material_id": "material_01" if kind == "material_processing" else None,
        "consent_id": "consent_01",
        "input_revision": 1,
        "generation": 1,
        "attempt": 1,
        "lease_owner": "worker_01",
        "schema_version": "1.0",
        "budget_micros": 500_000,
        "spent_micros": 0,
        "cancel_requested": False,
    }
    return JobContext.model_validate(defaults | changes)
