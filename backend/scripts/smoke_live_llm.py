"""Manually exercise the three Agents with synthetic inputs and Chat Completions."""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from time import monotonic
from typing import NoReturn
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, ValidationError

from app.application.agents import generate_assessment, generate_knowledge, generate_plan
from app.application.agents.common import JobBoundModelPort
from app.application.ports import ContractError, ToolError
from app.application.schemas.agent import (
    AssessmentOutput,
    KnowledgeOutput,
    PlanningInput,
    PlanningOutput,
)
from app.application.schemas.internal import (
    JobContext,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    SearchResult,
)
from app.config import Settings
from tests.fakes.agent_inputs import (
    assessment_batch,
    assessment_context,
    knowledge_batch,
    knowledge_context,
    planning_context,
    planning_example_json,
)
from tests.fakes.agent_ports import FakeReadTools

OUTPUT_TYPES = {
    model.__name__: model for model in (KnowledgeOutput, AssessmentOutput, PlanningOutput)
}


def completion_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ContractError("LLM_CONFIG_INVALID", "LLM_BASE_URL must be an HTTPS API URL.")
    if parsed.path.endswith("/chat/completions"):
        return url
    if not parsed.path:
        url += "/v1"
    return url + "/chat/completions"


def unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def reject_json_constant(_: str) -> NoReturn:
    raise ValueError("Non-JSON number")


def elapsed_ms(start: float) -> int:
    return round((monotonic() - start) * 1000)


@dataclass
class SmokeModelPort:
    client: httpx.AsyncClient
    endpoint: str
    model: str
    api_key: SecretStr = field(repr=False)
    usage: ModelUsage | None = field(default=None, init=False)
    _attempted: bool = field(default=False, init=False)

    async def generate_structured(self, ctx: JobContext, request: ModelRequest) -> ModelResponse:
        if self._attempted or request.allowed_tools or request.schema_version != ctx.schema_version:
            raise ContractError("INTERNAL_ERROR", "Invalid smoke model invocation.")
        output_type = OUTPUT_TYPES.get(request.output_schema_name)
        if output_type is None:
            raise ContractError("INTERNAL_ERROR", "Unsupported smoke output type.")
        self._attempted = True
        schema = json.dumps(
            output_type.model_json_schema(), ensure_ascii=False, separators=(",", ":")
        )
        # JSON mode needs an explicit instruction. Keep the Agent's original messages intact.
        messages = [
            {"role": "system", "content": f"返回一个符合以下 JSON Schema 的 JSON 对象。\n{schema}"},
            *(message.model_dump(mode="json") for message in request.messages),
        ]
        started = monotonic()
        try:
            async with asyncio.timeout(request.timeout_seconds):
                response = await self.client.post(
                    self.endpoint,
                    headers={"Authorization": f"Bearer {self.api_key.get_secret_value()}"},
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": request.temperature,
                        "max_tokens": request.max_output_tokens,
                        "response_format": {"type": "json_object"},
                        "stream": False,
                    },
                    timeout=request.timeout_seconds,
                    follow_redirects=False,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise ContractError("MODEL_TIMEOUT", "Model request timed out.") from None
        except httpx.HTTPError:
            raise ContractError("MODEL_UNAVAILABLE", "Model transport failed.") from None
        if not response.is_success:
            code = {408: "MODEL_TIMEOUT", 429: "RATE_LIMITED", 504: "MODEL_TIMEOUT"}
            raise ContractError(
                code.get(response.status_code, "MODEL_UNAVAILABLE"), "Model request failed."
            )
        try:
            envelope = response.json(
                object_pairs_hook=unique_json_object, parse_constant=reject_json_constant
            )
            if not isinstance(envelope, dict) or envelope.get("error"):
                raise ValueError("Invalid completion envelope")
            usage = envelope.get("usage")
            if isinstance(usage, dict):
                try:
                    self.usage = ModelUsage.model_validate(
                        {
                            "input_tokens": usage.get("prompt_tokens"),
                            "output_tokens": usage.get("completion_tokens"),
                        }
                    )
                except ValidationError:
                    pass
            (choice,) = envelope["choices"]
            message = choice["message"]
            if (
                choice["finish_reason"] != "stop"
                or message.get("refusal")
                or message.get("tool_calls")
            ):
                raise ValueError("Incomplete or non-text completion")
            content = message["content"]
            if not isinstance(content, str):
                raise ValueError("Completion content must be text")
            json.loads(
                content, object_pairs_hook=unique_json_object, parse_constant=reject_json_constant
            )
            output = output_type.model_validate_json(content, strict=True)
            model_id = envelope["model"]
            if not isinstance(model_id, str) or not model_id.strip():
                raise ValueError("Missing model identifier")
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise ContractError("MODEL_OUTPUT_INVALID", "Model output failed validation.") from None
        if self.usage is None:
            raise ContractError("MODEL_USAGE_UNAVAILABLE", "Provider token counts are unavailable.")
        return ModelResponse(
            model_id=model_id,
            output=output,
            usage=self.usage,
            latency_ms=elapsed_ms(started),
            # ModelResponse requires a value, but this script has no tariff or billing ledger.
            cost_micros=0,
        )


def print_result(
    scenario: str, code: str | None, started: float, usage: ModelUsage | None = None
) -> None:
    print(
        json.dumps(
            {
                "scenario": scenario,
                "status": "PASS" if code is None else "FAIL",
                "error_code": code,
                "elapsed_ms": elapsed_ms(started),
                "input_tokens": usage.input_tokens if usage is not None else None,
                "output_tokens": usage.output_tokens if usage is not None else None,
            }
        )
    )


async def run_scenarios(client: httpx.AsyncClient, settings: Settings) -> int:
    started = monotonic()
    try:
        endpoint = completion_url(settings.llm_base_url)
        model = settings.llm_model.strip()
        if not model or not settings.llm_api_key.get_secret_value().strip():
            raise ValueError("Missing model configuration")
    except (ContractError, ValueError):
        print_result("configuration", "LLM_CONFIG_INVALID", started)
        return 1

    planning = PlanningInput.model_validate_json(planning_example_json()[0], strict=True)
    scenarios = (
        ("knowledge", generate_knowledge, knowledge_batch(), knowledge_context()),
        ("assessment", generate_assessment, assessment_batch(), assessment_context()),
        ("planning", generate_plan, planning, planning_context(planning)),
    )
    failed = False
    for scenario, generate, agent_input, ctx in scenarios:
        started = monotonic()
        port = SmokeModelPort(client, endpoint, model, settings.llm_api_key)
        tools = FakeReadTools(SearchResult(items=[], total=0))
        code = None
        try:
            await generate(agent_input, tools, JobBoundModelPort(ctx, port))
        except (ContractError, ToolError) as error:
            code = error.code
        except Exception:
            code = "INTERNAL_ERROR"
        print_result(scenario, code, started, port.usage)
        failed |= code is not None
    return int(failed)


async def main() -> int:
    started = monotonic()
    try:
        settings = Settings()
    except (ValueError, OSError):
        print_result("configuration", "LLM_CONFIG_INVALID", started)
        return 1
    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            return await run_scenarios(client, settings)
    except Exception:
        print_result("smoke", "INTERNAL_ERROR", started)
        return 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    started = monotonic()
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print_result("smoke", "JOB_CANCELLED", started)
        raise SystemExit(130) from None
