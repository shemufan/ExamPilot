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
def test_knowledge_truncation_is_distinguished_from_invalid_json(host):
    settings = Settings(
        app_env="test",
        llm_base_url=f"https://{host}/v1",
        llm_model="deepseek-flash",
        llm_api_key=SecretStr("fixture"),
        llm_input_micros_per_million=1,
        llm_output_micros_per_million=1,
    )
    request = ModelRequest(
        output_schema_name="KnowledgeOutput",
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
                    job_context("material_processing"), request
                )
            assert raised.value.code == "MODEL_OUTPUT_INVALID"
            assert "长度限制" in failed_result("extract_knowledge", raised.value).error.message
            jobs.settle.assert_awaited_once()

    asyncio.run(exercise())
