from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.entrypoints.api.main import create_app
from app.entrypoints.api.routes.plans import PlanPatchBody


def test_planning_endpoints_and_statuses_match_contract():
    contract = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
    expected = yaml.safe_load(contract.read_text(encoding="utf-8"))["paths"]
    live = create_app().openapi()["paths"]
    operations = {f"api{number}" for number in range(40, 51)}
    verified = set()
    for path, methods in expected.items():
        for method, operation in methods.items():
            if isinstance(operation, dict) and operation.get("operationId") in operations:
                registered = live[path][method]
                assert registered["operationId"] == operation["operationId"]
                if "requestBody" in operation:
                    assert "requestBody" in registered
                assert {
                    code for code in operation["responses"] if code.startswith("2")
                } <= registered["responses"].keys()
                verified.add(registered["operationId"])
    assert verified == operations


def test_edit_distinguishes_omitted_and_null_fixed_start_and_checks_timestamp():
    fields = {"taskKey": "test_task", "priority": 4}
    base = {"revision": 1, "idempotencyKey": "fixture"}
    omitted = PlanPatchBody.model_validate({**base, "taskEdits": [fields]})
    cleared = PlanPatchBody.model_validate(
        {**base, "taskEdits": [{**fields, "fixedStartAt": None}]}
    )
    assert "fixed_start_at" not in omitted.task_edits[0].model_fields_set
    assert cleared.task_edits[0].fixed_start_at is None
    with pytest.raises(ValidationError):
        PlanPatchBody.model_validate(
            {**base, "taskEdits": [{**fields, "fixedStartAt": "2026-12-08T09:00:10Z"}]}
        )
