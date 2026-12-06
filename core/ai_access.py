"""How a workspace reaches a model, and who pays for it.

| mode       | key                               | available when                                   |
| ---------- | --------------------------------- | ------------------------------------------------ |
| deployment | the server's own keys (LLM_ROUTES) | self-hosted copies only                          |
| free       | the operator's free-tier Gemini key | FREE_TIER_GEMINI_API_KEY is set; daily caps apply |
| own        | the workspace's key, encrypted     | DAELYS_SECRETS_KEY is set                        |

A workspace with no saved choice gets 'deployment' on a self-hosted copy and 'free' on a hosted one.
The free tier counts every model attempt in Redis against two caps, per workspace and in total, and refuses
calls when Redis is unreachable: the operator must never be billed because a counter was down.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.db import tenant_tx
from core.errors import NotConfigured
from core.llm import LLM, Route, get_llm, parse_routes, providers_for
from core.queue import get_redis
from core.secrets import decrypt

MODES = ("deployment", "free", "own")
PROVIDERS = ("anthropic", "gemini")


class FreeTierExhausted(Exception):
    """Today's free-tier calls are used up (this workspace's cap or the deployment's total)."""


@dataclass(frozen=True)
class AiSettings:
    mode: str
    provider: str | None = None
    model: str | None = None
    key_ciphertext: str | None = None
    key_hint: str | None = None
    saved: bool = False


def available_modes() -> list[str]:
    settings = get_settings()
    modes = []
    if settings.daelys_mode == "self_hosted":
        modes.append("deployment")
    if settings.free_tier_gemini_api_key is not None:
        modes.append("free")
    if settings.daelys_secrets_key is not None:
        modes.append("own")
    return modes


def default_mode() -> str:
    settings = get_settings()
    if settings.daelys_mode == "self_hosted":
        return "deployment"
    return "free" if settings.free_tier_gemini_api_key is not None else "own"


def default_model(provider: str) -> str:
    settings = get_settings()
    if provider == "gemini":
        return settings.free_tier_model
    anthropic_routes = [r.model for r in parse_routes(settings.llm_routes) if r.provider == "anthropic"]
    return anthropic_routes[0] if anthropic_routes else "claude-sonnet-5-5"


async def load_settings(session: AsyncSession) -> AiSettings:
    row = (
        await session.execute(
            text("SELECT mode, provider, model, key_ciphertext, key_hint FROM workspace_ai")
        )
    ).first()
    if row is None:
        return AiSettings(mode=default_mode())
    return AiSettings(row.mode, row.provider, row.model, row.key_ciphertext, row.key_hint, saved=True)


async def workspace_llm(tenant_id: UUID) -> LLM:
    """The model client for this workspace's chosen mode.

    Raises NotConfigured, with a next step, if unusable."""
    async with tenant_tx(tenant_id) as s:
        ai = await load_settings(s)
    if ai.mode not in available_modes():
        raise NotConfigured(
            f"AI access '{ai.mode}' isn't available on this server; choose another in Settings"
        )
    if ai.mode == "deployment":
        try:
            return get_llm()
        except NotConfigured as exc:
            raise NotConfigured(
                "No AI key is set up for this workspace yet. An owner can add one in Settings → AI access."
            ) from exc
    if ai.mode == "free":
        free_key = get_settings().free_tier_gemini_api_key
        assert free_key is not None  # guaranteed by available_modes()
        model = get_settings().free_tier_model
        return LLM(
            [Route("gemini", model)],
            providers_for(None, free_key.get_secret_value()),
            key_source="free",
            quota=take_free_call,
        )
    if not ai.provider or not ai.key_ciphertext:
        raise NotConfigured("no API key saved for this workspace; add one in Settings")
    key = decrypt(ai.key_ciphertext)
    providers = providers_for(key, None) if ai.provider == "anthropic" else providers_for(None, key)
    return LLM([Route(ai.provider, ai.model or default_model(ai.provider))], providers, key_source="own")


def _day() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


async def take_free_call(tenant_id: UUID) -> None:
    """Reserve one free-tier call, or raise FreeTierExhausted. Both counters reset at midnight UTC."""
    settings = get_settings()
    day = _day()
    workspace_key, total_key = f"free:{day}:{tenant_id}", f"free:{day}:total"
    redis = get_redis()
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(workspace_key)
            pipe.expire(workspace_key, 2 * 86400, nx=True)
            pipe.incr(total_key)
            pipe.expire(total_key, 2 * 86400, nx=True)
            used, _, total, _ = await pipe.execute()
        over_workspace = int(used) > settings.free_tier_daily_calls_per_workspace
        if over_workspace or int(total) > settings.free_tier_daily_calls_total:
            async with redis.pipeline(transaction=True) as pipe:
                pipe.decr(workspace_key)
                pipe.decr(total_key)
                await pipe.execute()
            raise FreeTierExhausted(
                "Today's free AI calls are used up. They reset at midnight UTC, "
                "or add your own API key in Settings."
            )
    except (RedisError, OSError) as exc:
        raise FreeTierExhausted("The free tier is unavailable right now; try again shortly.") from exc


async def free_usage(tenant_id: UUID) -> dict[str, int]:
    settings = get_settings()
    day = _day()
    try:
        used, total = await get_redis().mget(f"free:{day}:{tenant_id}", f"free:{day}:total")
    except (RedisError, OSError):
        used = total = None
    return {
        "used_today": int(used or 0),
        "limit_per_workspace": settings.free_tier_daily_calls_per_workspace,
        "used_today_all_workspaces": int(total or 0),
        "limit_total": settings.free_tier_daily_calls_total,
    }
