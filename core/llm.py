"""Every LLM call goes through here: ordered provider/model fallback, Pydantic structured output, and one
`agent_runs` row per attempt (model, provider, prompt_version, tokens, latency, cost, status).

Fallback happens only on timeout, 429, 5xx, connection errors and refusals; a 4xx such as a bad request or bad
key fails immediately. A call served by any route other than the first is recorded with status 'fallback'.
"""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Generic, Protocol, TypeVar
from uuid import UUID

import anthropic
import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import text

from core.config import get_settings
from core.db import tenant_tx
from core.errors import NotConfigured

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# USD per million tokens (input, output). Unknown models are logged with cost NULL, never guessed.
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}


@dataclass(frozen=True)
class Route:
    provider: str
    model: str

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass(frozen=True)
class Completion(Generic[T]):
    parsed: T
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    parsed: T
    route: Route
    run_id: UUID
    fallback: bool


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMUnavailable(Exception):
    """Every route failed with a retryable error."""


class Provider(Protocol):
    name: str

    async def complete(
        self, model: str, system: str, user: str, output_type: type[T], max_tokens: int
    ) -> Completion[T]: ...


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout: float,
        http_client: anthropic.DefaultAsyncHttpxClient | None = None,
    ) -> None:
        # Retries are ours (next route), so the SDK makes one attempt per route.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0, http_client=http_client
        )

    async def complete(
        self, model: str, system: str, user: str, output_type: type[T], max_tokens: int
    ) -> Completion[T]:
        try:
            response = await self._client.messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=output_type,
            )
        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as exc:
            raise ProviderError(f"{type(exc).__name__}: {exc}", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            retryable = exc.status_code == 429 or exc.status_code >= 500
            raise ProviderError(f"HTTP {exc.status_code}: {exc.message}", retryable=retryable) from exc
        if response.stop_reason == "refusal":
            raise ProviderError("model refused", retryable=True)
        if response.parsed_output is None:
            raise ProviderError(f"no structured output (stop_reason={response.stop_reason})", retryable=True)
        return Completion(
            parsed=response.parsed_output,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


class GeminiProvider:
    """Google's Gemini API over plain HTTP (httpx is already a dependency; no extra SDK).

    The output schema goes in `responseJsonSchema` with every `$ref` inlined; the reply is validated with
    Pydantic, so a malformed answer is a retryable error like any other provider's."""

    name = "gemini"

    def __init__(
        self, api_key: str, base_url: str, timeout: float, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url, timeout=timeout, transport=transport, headers={"x-goog-api-key": api_key}
        )

    async def complete(
        self, model: str, system: str, user: str, output_type: type[T], max_tokens: int
    ) -> Completion[T]:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": json_schema(output_type),
                "maxOutputTokens": max_tokens,
            },
        }
        try:
            resp = await self._client.post(f"/v1beta/models/{model}:generateContent", json=body)
        except httpx.TransportError as exc:
            raise ProviderError(f"{type(exc).__name__}: {exc}", retryable=True) from exc
        if resp.status_code != 200:
            retryable = resp.status_code == 429 or resp.status_code >= 500
            raise ProviderError(f"HTTP {resp.status_code}: {resp.text[:300]}", retryable=retryable)
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(f"no candidates ({data.get('promptFeedback', {})})", retryable=True)
        finish = candidates[0].get("finishReason")
        if finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
            raise ProviderError(f"model refused ({finish})", retryable=True)
        raw = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []))
        try:
            parsed = output_type.model_validate_json(raw)
        except ValidationError as exc:
            raise ProviderError(f"no valid structured output (finish={finish})", retryable=True) from exc
        usage = data.get("usageMetadata", {})
        return Completion(
            parsed=parsed,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)),
        )


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON Schema with `$ref`s inlined and titles dropped.

    Gemini wants one self-contained tree."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: resolve(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved


def parse_routes(spec: str) -> list[Route]:
    routes = []
    for part in (p.strip() for p in spec.split(",")):
        provider, sep, model = part.partition(":")
        if not sep or not provider or not model:
            raise ValueError(f"invalid LLM route {part!r}; expected provider:model")
        routes.append(Route(provider, model))
    if not routes:
        raise ValueError("LLM_ROUTES is empty")
    return routes


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
    price = PRICES_PER_MTOK.get(model)
    if price is None:
        return None
    return (price[0] * input_tokens + price[1] * output_tokens) / Decimal(1_000_000)


Quota = Callable[[UUID], Awaitable[None]]


class LLM:
    """`key_source` says whose key pays ('deployment', 'free' or 'own'); `quota`, when set, runs before every
    attempt and raises to stop the call (the free tier's daily caps)."""

    def __init__(
        self,
        routes: list[Route],
        providers: dict[str, Provider],
        *,
        key_source: str = "deployment",
        quota: Quota | None = None,
    ) -> None:
        missing = {r.provider for r in routes} - providers.keys()
        if missing:
            raise NotConfigured(f"no provider configured for: {', '.join(sorted(missing))}")
        self.routes = routes
        self.key_source = key_source
        self._providers = providers
        self._quota = quota

    async def structured(
        self,
        *,
        tenant_id: UUID,
        agent: str,
        prompt_version: str,
        system: str,
        user: str,
        output_type: type[T],
        max_tokens: int = 16000,
    ) -> LLMResult[T]:
        errors: list[str] = []
        for index, route in enumerate(self.routes):
            if self._quota is not None:
                await self._quota(tenant_id)
            started = time.perf_counter()
            try:
                result = await self._providers[route.provider].complete(
                    route.model, system, user, output_type, max_tokens
                )
            except ProviderError as exc:
                latency = int((time.perf_counter() - started) * 1000)
                await _record(
                    tenant_id, agent, route, prompt_version, "error", latency, self.key_source, error=str(exc)
                )
                log.warning("llm.attempt_failed", extra={"route": str(route), "error": str(exc)})
                if not exc.retryable:
                    raise
                errors.append(f"{route}: {exc}")
                continue
            latency = int((time.perf_counter() - started) * 1000)
            status = "ok" if index == 0 else "fallback"
            run_id = await _record(
                tenant_id,
                agent,
                route,
                prompt_version,
                status,
                latency,
                self.key_source,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
            if index:
                log.warning("llm.served_by_fallback", extra={"route": str(route), "agent": agent})
            return LLMResult(parsed=result.parsed, route=route, run_id=run_id, fallback=index > 0)
        raise LLMUnavailable("; ".join(errors))


async def _record(
    tenant_id: UUID,
    agent: str,
    route: Route,
    prompt_version: str,
    status: str,
    latency_ms: int,
    key_source: str,
    *,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    error: str | None = None,
) -> UUID:
    cost = (
        estimate_cost(route.model, input_tokens, output_tokens)
        if input_tokens is not None and output_tokens is not None
        else None
    )
    async with tenant_tx(tenant_id) as s:
        run_id = await s.scalar(
            text("""
                INSERT INTO agent_runs (tenant_id, agent, provider, model, prompt_version, input_tokens,
                    output_tokens, latency_ms, cost_usd, status, error, key_source)
                VALUES (:t, :agent, :provider, :model, :pv, :inp, :out, :lat, :cost, :status, :error, :src)
                RETURNING id
            """),
            {
                "t": tenant_id,
                "agent": agent,
                "provider": route.provider,
                "model": route.model,
                "pv": prompt_version,
                "inp": input_tokens,
                "out": output_tokens,
                "lat": latency_ms,
                "cost": cost,
                "status": status,
                "error": (error or "")[:2000] or None,
                "src": key_source,
            },
        )
    return UUID(str(run_id))


def providers_for(anthropic_key: str | None, gemini_key: str | None) -> dict[str, Provider]:
    settings = get_settings()
    providers: dict[str, Provider] = {}
    if anthropic_key:
        providers["anthropic"] = AnthropicProvider(
            anthropic_key, settings.anthropic_api_base, settings.llm_timeout_seconds
        )
    if gemini_key:
        providers["gemini"] = GeminiProvider(
            gemini_key, settings.gemini_api_base, settings.llm_timeout_seconds
        )
    return providers


def get_llm(routes_spec: str | None = None) -> LLM:
    """The deployment's own keys and routes (LLM_ROUTES).

    Workspaces reach models through core/ai_access.py."""
    settings = get_settings()
    routes = parse_routes(routes_spec or settings.llm_routes)
    providers = providers_for(
        settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None,
        settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None,
    )
    for route in routes:
        if route.provider not in providers:
            raise NotConfigured(f"{route.provider.upper()}_API_KEY is not set")
    return LLM(routes, providers)
