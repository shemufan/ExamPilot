import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from backend.tests.fakes.workflow_ports import job_context
from pydantic import SecretStr

from app.application.errors import ContractError
from app.application.schemas.internal import ModelMessage, ModelRequest
from app.application.workflows.common import failed_result
from app.config import Settings
from app.infrastructure.material_model import MaterialModel


@pytest.mark.parametrize("host", ["api.deepseek.com", "proxy.example.org"])
@pytest.mark.parametrize(
    ("kind", "output", "stage"),
    [
        ("material_processing", "KnowledgeOutput", "extract_knowledge"),
        ("assessment_generation", "AssessmentOutput", "generate_questions"),
        ("plan_generation", "PlanningOutput", "generate_tasks"),
        ("replan", "PlanningOutput", "generate_tasks"),
    ],
)
def test_truncated_structured_output_has_task_specific_message(host, kind, output, stage):
    settings = Settings(
        app_env="test",
        llm_base_url=f"https://{host}/v1",
        llm_model="deepseek-flash",
        llm_api_key=SecretStr("fixture"),
        llm_input_micros_per_million=1,
        llm_output_micros_per_million=1,
    )
    request = ModelRequest(
        output_schema_name=output,
        schema_version="1.0",
        messages=[ModelMessage(role="user", content="sample")],
        allowed_tools=[],
        max_output_tokens=4096,
    )
    jobs = AsyncMock()

    def respond(req):
        body = json.loads(req.content)
        if host == "api.deepseek.com":
            assert body["thinking"] == {"type": "disabled"}
        else:
            assert "thinking" not in body
        return httpx.Response(
            200,
            json={
                "usage": {"prompt_tokens": 15, "completion_tokens": 4096},
                "choices": [{"finish_reason": "length", "message": {"content": "{"}}],
            },
        )

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(ContractError) as raised:
                await MaterialModel(settings, jobs, client).generate_structured(
                    job_context(kind), request
                )
            assert raised.value.code == "MODEL_OUTPUT_INVALID"
            assert "长度限制" in failed_result(stage, raised.value).error.message
            jobs.settle.assert_awaited_once()

    asyncio.run(exercise())


@pytest.mark.parametrize("refused", [False, True])
def test_plan_bad_schema_is_distinct_from_refusal(refused):
    settings = Settings(
        app_env="test",
        llm_base_url="https://proxy.example.org/v1",
        llm_model="fixture",
        llm_api_key=SecretStr("fixture"),
        llm_input_micros_per_million=1,
        llm_output_micros_per_million=1,
    )
    request = ModelRequest(
        output_schema_name="PlanningOutput",
        schema_version="1.0",
        messages=[ModelMessage(role="user", content="sample")],
        allowed_tools=[],
    )

    def respond(req):
        message = {"content": "{}", "refusal": "declined" if refused else None}
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": message}]}
        )

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(ContractError) as raised:
                await MaterialModel(settings, AsyncMock(), client).generate_structured(
                    job_context("plan_generation"), request
                )
            assert raised.value.code == "MODEL_OUTPUT_INVALID"
            assert raised.value.details == (
                {} if refused else {"reason": "planning_invalid_structure"}
            )

    asyncio.run(exercise())
