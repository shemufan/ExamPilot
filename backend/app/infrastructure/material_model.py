import asyncio
import json
import logging
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import ceil
from time import monotonic
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from app.application.errors import ContractError
from app.application.schemas.agent import (
    AssessmentOutput,
    KnowledgeOutput,
    PlanningOutput,
    QuestionOutput,
)
from app.application.schemas.internal import JobContext, ModelRequest, ModelResponse, ModelUsage
from app.config import Settings
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs

logger = logging.getLogger(__name__)


def _retry_delay(value: str) -> int:
    value = value.strip()
    if value.isascii() and value.isdigit():
        significant_digits = value.lstrip("0")
        if len(significant_digits) > 10:
            return 2**31 - 1
        return min(int(significant_digits or "0"), 2**31 - 1)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0, ceil((retry_at - datetime.now(UTC)).total_seconds()))
    except (OverflowError, ValueError):
        return 0


class MaterialModel:
    def __init__(
        self, settings: Settings, jobs: PostgresMaterialJobs, client: httpx.AsyncClient
    ) -> None:
        self.settings = settings
        self.jobs = jobs
        self.client = client

    def _configuration(self) -> tuple[str, str, str, int, int]:
        settings = self.settings
        url = settings.llm_base_url.strip().rstrip("/")
        try:
            parsed = urlsplit(url)
            valid_url = bool(
                parsed.scheme == "https"
                and parsed.hostname
                and parsed.username is None
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            valid_url = False
        secret = settings.llm_api_key.get_secret_value()
        input_rate, output_rate = (
            settings.llm_input_micros_per_million,
            settings.llm_output_micros_per_million,
        )
        if (
            not valid_url
            or not settings.llm_model
            or not secret
            or input_rate is None
            or output_rate is None
        ):
            raise ContractError("MODEL_UNAVAILABLE", "外部模型或费率尚未配置。")
        if not parsed.path.endswith("/chat/completions"):
            url += "/chat/completions" if parsed.path else "/v1/chat/completions"
        return url, settings.llm_model, secret, input_rate, output_rate

    async def generate_structured(self, ctx: JobContext, request: ModelRequest) -> ModelResponse:
        schema_type = {
            "material_processing": KnowledgeOutput,
            "assessment_generation": AssessmentOutput,
            "plan_generation": PlanningOutput,
            "replan": PlanningOutput,
            "course_question": QuestionOutput,
        }.get(ctx.kind)
        if (
            schema_type is None
            or request.output_schema_name != schema_type.__name__
            or request.allowed_tools
        ):
            raise ContractError("INTERNAL_ERROR", "模型请求超出当前任务的配置范围。")
        endpoint, model_id, secret, input_rate, output_rate = self._configuration()
        schema = json.dumps(schema_type.model_json_schema(), ensure_ascii=False)
        body = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": f"返回符合以下 JSON Schema 的 JSON 对象。\n{schema}"},
                *(message.model_dump(mode="json") for message in request.messages),
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        if urlsplit(endpoint).hostname == "api.deepseek.com" and model_id in {
            "deepseek-flash",
            "deepseek-v4-flash",
            "deepseek-v4.1-flash",
        }:
            # Reserve the finite completion budget for the structured JSON output.
            body["thinking"] = {"type": "disabled"}
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # Count all request bytes and an allowance for server-side message framing.
        input_bound = len(encoded) + 1024
        output_bound = request.max_output_tokens

        def cost(input_tokens: int, output_tokens: int) -> int:
            return (input_tokens * input_rate + output_tokens * output_rate + 999_999) // 1_000_000

        reserved = cost(input_bound, output_bound)
        await self.jobs.reserve(ctx, reserved)
        started = monotonic()
        try:
            async with asyncio.timeout(request.timeout_seconds):
                response = await self.client.post(
                    endpoint,
                    content=encoded,
                    headers={
                        "Authorization": f"Bearer {secret}",
                        "Content-Type": "application/json",
                    },
                    timeout=request.timeout_seconds,
                    follow_redirects=False,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise ContractError("MODEL_TIMEOUT", "模型请求超时。", True) from None
        except httpx.HTTPError:
            raise ContractError("MODEL_UNAVAILABLE", "外部模型暂不可用。", True) from None

        if response.status_code in {408, 504}:
            raise ContractError("MODEL_TIMEOUT", "模型请求超时。", True)
        if not response.is_success:
            delay = _retry_delay(response.headers.get("retry-after", ""))
            raise ContractError(
                "MODEL_UNAVAILABLE",
                "外部模型请求失败。",
                response.status_code in {429, 503},
                details={"retry_after_seconds": delay},
            )

        try:
            envelope = response.json()
            reported = envelope.get("usage")
            if reported is None:
                usage = ModelUsage(input_tokens=input_bound, output_tokens=output_bound)
            else:
                usage = ModelUsage(
                    input_tokens=reported["prompt_tokens"],
                    output_tokens=reported["completion_tokens"],
                )
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ContractError("MODEL_OUTPUT_INVALID", "无法读取模型响应。", True) from None
        actual = cost(usage.input_tokens, usage.output_tokens)
        if reported is not None:
            await self.jobs.settle(ctx, reserved, actual)
        latency = round((monotonic() - started) * 1000)
        logger.info(
            "material_model_call model_id=%s input_tokens=%d output_tokens=%d "
            "latency_ms=%d cost_micros=%d estimated=%s",
            model_id,
            usage.input_tokens,
            usage.output_tokens,
            latency,
            actual,
            reported is None,
        )
        if usage.input_tokens > input_bound or usage.output_tokens > output_bound:
            raise ContractError("BUDGET_EXCEEDED", "模型返回的用量超过预留上限。")
        try:
            (choice,) = envelope["choices"]
            if choice["finish_reason"] == "length" and schema_type is KnowledgeOutput:
                logger.warning("knowledge_output_truncated output_tokens=%d", usage.output_tokens)
                raise ContractError(
                    "MODEL_OUTPUT_INVALID",
                    "知识点提取结果过长。",
                    True,
                    details={"reason": "knowledge_truncated"},
                )
            if choice["finish_reason"] == "length" and schema_type is AssessmentOutput:
                logger.warning("assessment_output_truncated output_tokens=%d", usage.output_tokens)
                raise ContractError(
                    "MODEL_OUTPUT_INVALID",
                    "测验题目超出输出长度。",
                    True,
                    details={"reason": "assessment_truncated"},
                )
            if choice["finish_reason"] == "length" and schema_type is PlanningOutput:
                logger.warning("planning_output_truncated output_tokens=%d", usage.output_tokens)
                raise ContractError(
                    "MODEL_OUTPUT_INVALID",
                    "学习计划候选超出输出长度。",
                    True,
                    details={"reason": "planning_truncated"},
                )
            message = choice["message"]
            if (
                choice["finish_reason"] != "stop"
                or message.get("refusal")
                or message.get("tool_calls")
            ):
                raise ValueError("Incomplete model output")
            output = schema_type.model_validate_json(message["content"], strict=True)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            # Only a completed, non-refused response reached DTO validation.
            if schema_type is PlanningOutput and isinstance(error, ValidationError):
                raise ContractError(
                    "MODEL_OUTPUT_INVALID",
                    "规划候选结构无效。",
                    True,
                    details={"reason": "planning_invalid_structure"},
                ) from None
            raise ContractError(
                "MODEL_OUTPUT_INVALID", "模型输出不符合当前任务契约。", True
            ) from None
        return ModelResponse(
            model_id=model_id, output=output, usage=usage, latency_ms=latency, cost_micros=actual
        )
