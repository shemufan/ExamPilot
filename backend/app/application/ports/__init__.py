"""Application port definitions; Agent I/O ports follow interface-contracts.md §7."""

from typing import Protocol

from .contracts import (
    BoundReadTools,
    CheckpointPort,
    DataPort,
    ModelPort,
    PublicationPort,
    ReadTools,
    SchedulerPort,
    WorkflowPorts,
    WorkflowRunner,
)
from .errors import ContractError, ToolError

__all__ = [
    "DatabaseProbe",
    "BoundReadTools",
    "CheckpointPort",
    "DataPort",
    "ModelPort",
    "PublicationPort",
    "ReadTools",
    "SchedulerPort",
    "WorkflowPorts",
    "WorkflowRunner",
    "ContractError",
    "ToolError",
]


class DatabaseProbe(Protocol):
    async def check(self) -> None: ...
