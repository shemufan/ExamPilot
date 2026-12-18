"""Infrastructure adapter for lightweight LLM intent routing with deterministic fallback."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from app.application.agents.planning.router import (
    PlanChatFacts,
    PlanRouterDecision,
    build_router_messages,
    fallback_classify_intent,
    is_simple_greeting,
)
from app.config import Settings

logger = logging.getLogger(__name__)


class LlmPlanChatRouter:
    """Fast, strictly bounded intent classifier that gracefully falls back to rules."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    def _endpoint_config(self) -> tuple[str, str, str] | None:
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
        if (
            not valid_url
            or not settings.llm_model
            or not secret
            or settings.llm_input_micros_per_million is None
            or settings.llm_output_micros_per_million is None
        ):
            return None
        if not parsed.path.endswith("/chat/completions"):
            url += "/chat/completions" if parsed.path else "/v1/chat/completions"
        return url, settings.llm_model, secret

    async def classify(
        self,
        message: str,
        facts: PlanChatFacts,
        *,
        allow_llm: bool,
    ) -> tuple[PlanRouterDecision, Literal["llm", "fallback"]]:
        if is_simple_greeting(message) or not allow_llm:
            return fallback_classify_intent(message, facts), "fallback"

        config = self._endpoint_config()
        if config is None:
            return fallback_classify_intent(message, facts), "fallback"

        endpoint, model_id, secret = config
        body: dict[str, object] = {
            "model": model_id,
            "messages": build_router_messages(message, facts),
            "temperature": 0.1,
            "max_tokens": 420,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        if urlsplit(endpoint).hostname == "api.deepseek.com" and model_id in {
            "deepseek-flash",
            "deepseek-v4-flash",
            "deepseek-v4.1-flash",
        }:
            body["thinking"] = {"type": "disabled"}

        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            if self._client is not None:
                response = await self._send(self._client, endpoint, secret, encoded)
            else:
                async with httpx.AsyncClient() as client:
                    response = await self._send(client, endpoint, secret, encoded)
            if not response.is_success:
                logger.warning("plan_chat_router_http_error status=%d", response.status_code)
                return fallback_classify_intent(message, facts), "fallback"
            envelope = response.json()
            (choice,) = envelope["choices"]
            if choice.get("finish_reason") != "stop":
                return fallback_classify_intent(message, facts), "fallback"
            raw_content = choice["message"]["content"]
            decision = PlanRouterDecision.model_validate_json(raw_content, strict=True)
            valid_ids = {course.course_id for course in facts.courses}
            if decision.target_course_id not in valid_ids:
                fallback_id = facts.courses[0].course_id if facts.courses else None
                decision = decision.model_copy(update={"target_course_id": fallback_id})
            return decision, "llm"
        except (
            TimeoutError,
            httpx.HTTPError,
            ValueError,
            ValidationError,
            KeyError,
            TypeError,
        ) as exc:
            logger.warning("plan_chat_router_fallback error_type=%s", type(exc).__name__)
            return fallback_classify_intent(message, facts), "fallback"

    async def _send(
        self, client: httpx.AsyncClient, endpoint: str, secret: str, encoded: bytes
    ) -> httpx.Response:
        async with asyncio.timeout(8.0):
            return await client.post(
                endpoint,
                content=encoded,
                headers={
                    "Authorization": f"Bearer {secret}",
                    "Content-Type": "application/json",
                },
                timeout=8.0,
                follow_redirects=False,
            )
