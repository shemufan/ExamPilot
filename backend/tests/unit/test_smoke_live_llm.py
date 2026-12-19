import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from app.application.ports import ContractError
from app.application.schemas.internal import ModelMessage, ModelRequest
from app.config import Settings
from scripts.smoke_live_llm import SmokeModelPort, completion_url, run_scenarios
from tests.fakes.agent_inputs import knowledge_context, planning_example_json

ENDPOINT = "https://example.invalid/v1/chat/completions"
USAGE = {"prompt_tokens": 37, "completion_tokens": 12}
VALID = '{"schema_version":"1.0","knowledge_points":[]}'


def envelope(content=VALID, *, finish_reason="stop", usage=USAGE):
    return {
        "model": "provider-model",
        "choices": [{"finish_reason": finish_reason, "message": {"content": content}}],
        "usage": usage,
    }


def smoke_settings():
    return Settings(
        _env_file=None,
        llm_base_url="https://example.invalid/v1",
        llm_model="configured-model",
        llm_api_key=SecretStr("test-token"),
    )


def test_one_request_preserves_messages_and_limits():
    request = ModelRequest(
        schema_version="1.0",
        output_schema_name="KnowledgeOutput",
        messages=[
            ModelMessage(role="system", content="指令"),
            ModelMessage(role="user", content="数据"),
        ],
        allowed_tools=[],
        max_output_tokens=4096,
    )
    seen = []

    def respond(sent):
        seen.append(sent)
        return httpx.Response(200, json=envelope())

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            port = SmokeModelPort(client, ENDPOINT, "configured-model", SecretStr("test-token"))
            return await port.generate_structured(knowledge_context(), request)

    result = asyncio.run(exercise())
    (sent,) = seen
    body = json.loads(sent.content)
    assert str(sent.url) == ENDPOINT
    assert sent.headers["Authorization"] == "Bearer test-token"
    assert body["model"] == "configured-model"
    assert body["messages"][1:] == [message.model_dump() for message in request.messages]
    assert body["messages"][0]["role"] == "system"
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == request.temperature
    assert body["max_tokens"] == request.max_output_tokens
    assert sent.extensions["timeout"]["read"] == request.timeout_seconds
    assert "tools" not in body
    assert "test_user" not in sent.content.decode()
    assert result.model_id == "provider-model"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (37, 12)


@pytest.mark.parametrize(
    ("status", "payload", "code", "counts"),
    [
        (200, envelope(f"```json\n{VALID}\n```"), "MODEL_OUTPUT_INVALID", (37, 12)),
        (200, envelope('{"schema_version":"1.0"}'), "MODEL_OUTPUT_INVALID", (37, 12)),
        (200, envelope(VALID[:-1] + ',"knowledge_points":[]}'), "MODEL_OUTPUT_INVALID", (37, 12)),
        (200, envelope(VALID, finish_reason="length"), "MODEL_OUTPUT_INVALID", (37, 12)),
        (504, {}, "MODEL_TIMEOUT", (None, None)),
        (429, {"error": "private response"}, "RATE_LIMITED", (None, None)),
        (401, {"error": "private response"}, "MODEL_UNAVAILABLE", (None, None)),
        (307, {}, "MODEL_UNAVAILABLE", (None, None)),
    ],
)
def test_only_metrics_are_printed_and_failed_scenarios_are_never_retried(
    status, payload, code, counts, capsys
):
    sent = []

    def respond(request):
        sent.append(request)
        return httpx.Response(status, json=payload, headers={"Location": "https://other.invalid"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await run_scenarios(client, smoke_settings())

    assert asyncio.run(exercise()) == 1
    assert len(sent) == 3
    captured = capsys.readouterr()
    rows = [json.loads(line) for line in captured.out.splitlines()]
    assert [row["scenario"] for row in rows] == ["knowledge", "assessment", "planning"]
    assert all(
        row.keys()
        == {"scenario", "status", "error_code", "elapsed_ms", "input_tokens", "output_tokens"}
        for row in rows
    )
    assert all(row["status"] == "FAIL" and row["error_code"] == code for row in rows)
    assert all((row["input_tokens"], row["output_tokens"]) == counts for row in rows)
    assert captured.err == ""
    assert all(secret not in captured.out for secret in ("test-token", "private response", VALID))


@pytest.mark.parametrize(
    ("usage", "status", "code", "counts", "exit_code"),
    [
        (USAGE, "PASS", None, (37, 12), 0),
        (None, "FAIL", "MODEL_USAGE_UNAVAILABLE", (None, None), 1),
        (USAGE | {"completion_tokens": True}, "FAIL", "MODEL_USAGE_UNAVAILABLE", (None, None), 1),
    ],
)
def test_three_public_agents_require_strict_results_and_actual_usage(
    usage, status, code, counts, exit_code, capsys
):
    assessment = {
        "schema_version": "1.0",
        "questions": [
            {
                "local_key": f"question_{index}",
                "knowledge_point_id": point,
                "stem": stem,
                "options": [{"option_id": key, "text": key} for key in "ABCD"],
                "correct_option_id": "A",
                "explanation": "Synthetic protocol test",
                "source_chunk_ids": [source],
            }
            for index, (point, stem, source) in enumerate(
                [
                    ("point_a", "Where does an unfinished process return?", "chunk_a"),
                    ("point_a", "What happens at the end of the time slice?", "chunk_a"),
                    ("point_b", "How are processes ordered?", "chunk_b"),
                ],
                start=1,
            )
        ],
    }
    outputs = iter([VALID, json.dumps(assessment), planning_example_json()[1]])
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=envelope(next(outputs), usage=usage))

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await run_scenarios(client, smoke_settings())

    assert asyncio.run(exercise()) == exit_code
    assert [request["max_tokens"] for request in sent] == [16384, 16384, 8192]
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["scenario"] for row in rows] == ["knowledge", "assessment", "planning"]
    assert all(row["status"] == status and row["error_code"] == code for row in rows)
    assert all((row["input_tokens"], row["output_tokens"]) == counts for row in rows)


@pytest.mark.parametrize(
    "url", ["http://example.invalid/v1", "https://u:p@example.invalid/v1?q=secret"]
)
def test_invalid_base_url_is_rejected_before_sending_credentials(url):
    with pytest.raises(ContractError, match="LLM_BASE_URL"):
        completion_url(url)
