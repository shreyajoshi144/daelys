"""Self-serve teams: first-run setup, signup, invites, members and the workspace's AI access."""

import logging
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import text

from api.deps import OwnerPrincipal
from api.routes.auth import set_session_cookie
from core import ai_access, workspaces
from core.ai_access import PROVIDERS, available_modes, free_usage, load_settings
from core.config import get_settings
from core.db import resolve_tenant_slug, tenant_tx
from core.errors import NotConfigured
from core.ratelimit import allow
from core.secrets import encrypt, hint
from core.security import Principal, Role, issue_token

router = APIRouter(tags=["workspace"])
log = logging.getLogger(__name__)

DEMO_SLUG = "tiffin-box"
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
Email = Annotated[str, Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Password = Annotated[str, Field(min_length=10, max_length=128)]
Name = Annotated[str, Field(min_length=1, max_length=80)]


class NewWorkspaceIn(BaseModel):
    workspace_name: Name
    slug: Slug
    display_name: Name
    email: Email
    password: Password


class InviteLookupIn(BaseModel):
    tenant: Annotated[str, Field(min_length=2, max_length=63)]
    token: str = Field(min_length=20, max_length=100)


class AcceptInviteIn(BaseModel):
    tenant: Slug
    token: str = Field(min_length=20, max_length=100)
    display_name: Name
    email: Email
    password: Password


class InviteIn(BaseModel):
    role: Literal["lead", "member", "viewer"]
    email: Email | None = None


class RoleIn(BaseModel):
    role: Literal["owner", "lead", "member", "viewer"]


class AiSettingsIn(BaseModel):
    mode: Literal["deployment", "free", "own"]
    provider: Literal["anthropic", "gemini"] | None = None
    model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:-]{1,80}$")
    api_key: str | None = Field(default=None, min_length=10, max_length=300)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _rate_limited(request: Request, action: str) -> None:
    limit = get_settings().signup_rate_limit_per_hour
    if not await allow(f"{action}:ip:{_client_ip(request)}", limit, window_seconds=3600):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts from this address; try later"
        )


def _sign_in(response: Response, account: workspaces.NewAccount, role: Role) -> None:
    set_session_cookie(response, issue_token(Principal(account.user_id, account.tenant_id, role)))


# --- public: what this server offers, setup, signup, invites ---------------------------------------------


@router.get("/auth/options")
async def options() -> dict[str, Any]:
    """Lets the sign-in screen offer the right next step: set up, create a workspace, or sign in."""
    settings = get_settings()
    return {
        "mode": settings.daelys_mode,
        "setup_needed": settings.daelys_mode == "self_hosted" and await workspaces.setup_needed(),
        "signup_open": settings.daelys_mode == "hosted",
        "free_tier": settings.free_tier_gemini_api_key is not None,
        "demo_workspace": DEMO_SLUG if await resolve_tenant_slug(DEMO_SLUG) else None,
        "demo_public": settings.demo_public and await resolve_tenant_slug(DEMO_SLUG) is not None,
    }


@router.post("/auth/demo", status_code=status.HTTP_204_NO_CONTENT)
async def enter_demo(request: Request, response: Response) -> None:
    """One click into the shared demo workspace as its owner, when the operator has made the demo public.
    Demo workspaces refuse team and AI-settings changes, so a visitor can explore and reset, not take over."""
    if not get_settings().demo_public:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the demo isn't public on this server")
    if not await allow(f"demo:ip:{_client_ip(request)}", get_settings().login_rate_limit_per_minute):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts; wait a minute")
    tenant_id = await resolve_tenant_slug(DEMO_SLUG)
    if tenant_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "there's no demo workspace on this server")
    async with tenant_tx(tenant_id) as s:
        owner = await s.scalar(
            text("""
                SELECT u.id FROM users u
                JOIN memberships m ON m.user_id = u.id JOIN tenants t ON t.id = u.tenant_id
                WHERE m.role = 'owner' AND t.is_demo ORDER BY u.created_at LIMIT 1
            """)
        )
    if owner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "there's no demo workspace on this server")
    set_session_cookie(response, issue_token(Principal(UUID(str(owner)), tenant_id, Role.owner)))


async def _refuse_in_demo(session: Any) -> None:
    if await session.scalar(text("SELECT is_demo FROM tenants")):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "The demo workspace's team and AI settings are fixed so every visitor sees the same demo.",
        )


@router.post("/auth/setup", status_code=status.HTTP_201_CREATED)
async def first_run_setup(body: NewWorkspaceIn, request: Request, response: Response) -> dict[str, str]:
    if get_settings().daelys_mode != "self_hosted":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not available on a hosted server; create a workspace")
    await _rate_limited(request, "setup")
    try:
        account = await workspaces.create_workspace(
            body.slug, body.workspace_name, body.display_name, body.email, body.password, first_only=True
        )
    except workspaces.SetupClosed:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "this server is already set up; ask its owner for an invite"
        ) from None
    except workspaces.SlugTaken:
        raise HTTPException(status.HTTP_409_CONFLICT, "that workspace address is taken") from None
    log.info("workspace.setup", extra={"tenant": str(account.tenant_id)})
    _sign_in(response, account, Role.owner)
    return {"tenant": body.slug}


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: NewWorkspaceIn, request: Request, response: Response) -> dict[str, str]:
    if get_settings().daelys_mode != "hosted":
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "signup is closed on this server; ask its owner for an invite"
        )
    await _rate_limited(request, "signup")
    try:
        account = await workspaces.create_workspace(
            body.slug, body.workspace_name, body.display_name, body.email, body.password
        )
    except workspaces.SlugTaken:
        raise HTTPException(status.HTTP_409_CONFLICT, "that workspace address is taken") from None
    log.info("workspace.signup", extra={"tenant": str(account.tenant_id)})
    _sign_in(response, account, Role.owner)
    return {"tenant": body.slug}


@router.post("/auth/invites/lookup")
async def invite_details(body: InviteLookupIn, request: Request) -> dict[str, Any]:
    """The token travels in the body, never the URL, so it can't end up in access logs."""
    if not await allow(f"invite:ip:{_client_ip(request)}", get_settings().login_rate_limit_per_minute):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts; wait a minute")
    tenant_id = await resolve_tenant_slug(body.tenant.lower())
    if tenant_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "this invite link isn't valid")
    async with tenant_tx(tenant_id) as s:
        try:
            invite = await workspaces.open_invite(s, body.token)
        except workspaces.InviteInvalid:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "this invite link is used, expired or revoked"
            ) from None
        name = await s.scalar(text("SELECT name FROM tenants"))
    return {"workspace_name": name, "role": invite["role"], "email": invite["email"]}


@router.post("/auth/invites/accept", status_code=status.HTTP_201_CREATED)
async def accept_invite(body: AcceptInviteIn, request: Request, response: Response) -> dict[str, str]:
    if not await allow(f"invite:ip:{_client_ip(request)}", get_settings().login_rate_limit_per_minute):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts; wait a minute")
    tenant_id = await resolve_tenant_slug(body.tenant)
    if tenant_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "this invite link isn't valid")
    try:
        account = await workspaces.accept_invite(
            tenant_id, body.token, body.display_name, body.email, body.password
        )
    except workspaces.InviteInvalid:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "this invite link is used, expired, revoked or for another email"
        ) from None
    except workspaces.AlreadyMember:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "that email already has an account here; sign in instead"
        ) from None
    async with tenant_tx(tenant_id) as s:
        role = Role(
            await s.scalar(text("SELECT role FROM memberships WHERE user_id = :u"), {"u": account.user_id})
        )
    _sign_in(response, account, role)
    return {"tenant": body.tenant}


# --- owner: invites and members ------------------------------------------------------------------------


@router.get("/invites")
async def list_invites(principal: OwnerPrincipal) -> list[dict[str, Any]]:
    async with tenant_tx(principal.tenant_id) as s:
        rows = await s.execute(
            text("""
                SELECT id, role, email, created_at, expires_at FROM invites
                WHERE accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now()
                ORDER BY created_at DESC
            """)
        )
        return [dict(r) for r in rows.mappings()]


@router.post("/invites", status_code=status.HTTP_201_CREATED)
async def create_invite(body: InviteIn, principal: OwnerPrincipal) -> dict[str, Any]:
    """The token appears in this response only. Share the path; it works once, for 7 days."""
    async with tenant_tx(principal.tenant_id) as s:
        await _refuse_in_demo(s)
    invite_id, token = await workspaces.create_invite(
        principal.tenant_id, principal.user_id, Role(body.role), body.email
    )
    async with tenant_tx(principal.tenant_id) as s:
        slug = await s.scalar(text("SELECT slug FROM tenants"))
    return {"id": invite_id, "path": f"/#/join/{slug}/{token}", "role": body.role, "email": body.email}


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(invite_id: UUID, principal: OwnerPrincipal) -> None:
    async with tenant_tx(principal.tenant_id) as s:
        await _refuse_in_demo(s)
        done = await s.execute(
            text(
                "UPDATE invites SET revoked_at = now() "
                "WHERE id = :i AND accepted_at IS NULL AND revoked_at IS NULL"
            ),
            {"i": invite_id},
        )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no open invite with that id")


async def _owner_count(s: Any) -> int:
    return int(await s.scalar(text("SELECT count(*) FROM memberships WHERE role = 'owner'")))


@router.put("/members/{user_id}/role", status_code=status.HTTP_204_NO_CONTENT)
async def change_role(user_id: UUID, body: RoleIn, principal: OwnerPrincipal) -> None:
    async with tenant_tx(principal.tenant_id) as s:
        await _refuse_in_demo(s)
        current = await s.scalar(text("SELECT role FROM memberships WHERE user_id = :u"), {"u": user_id})
        if current is None or current == "agent":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no member with that id")
        if current == "owner" and body.role != "owner" and await _owner_count(s) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "a workspace needs at least one owner")
        await s.execute(
            text("UPDATE memberships SET role = :r WHERE user_id = :u"), {"r": body.role, "u": user_id}
        )


@router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: UUID, principal: OwnerPrincipal) -> None:
    """Removes access (membership and password) but keeps the person's name on past events and decisions."""
    if user_id == principal.user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "you can't remove yourself")
    async with tenant_tx(principal.tenant_id) as s:
        await _refuse_in_demo(s)
        current = await s.scalar(text("SELECT role FROM memberships WHERE user_id = :u"), {"u": user_id})
        if current is None or current == "agent":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no member with that id")
        if current == "owner" and await _owner_count(s) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "a workspace needs at least one owner")
        await s.execute(text("DELETE FROM memberships WHERE user_id = :u"), {"u": user_id})
        await s.execute(text("UPDATE users SET password_hash = NULL WHERE id = :u"), {"u": user_id})


# --- owner: AI access ----------------------------------------------------------------------------------


@router.get("/settings/ai")
async def get_ai_settings(principal: OwnerPrincipal) -> dict[str, Any]:
    async with tenant_tx(principal.tenant_id) as s:
        ai = await load_settings(s)
        is_demo = bool(await s.scalar(text("SELECT is_demo FROM tenants")))
    return {
        "locked": is_demo,
        "mode": ai.mode,
        "provider": ai.provider,
        "model": ai.model,
        "key_hint": ai.key_hint,
        "available_modes": available_modes(),
        "providers": list(PROVIDERS),
        "default_models": {p: ai_access.default_model(p) for p in PROVIDERS},
        "free_tier": await free_usage(principal.tenant_id) if "free" in available_modes() else None,
    }


@router.put("/settings/ai", status_code=status.HTTP_204_NO_CONTENT)
async def put_ai_settings(body: AiSettingsIn, principal: OwnerPrincipal) -> None:
    async with tenant_tx(principal.tenant_id) as s:
        await _refuse_in_demo(s)
    if body.mode not in available_modes():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"'{body.mode}' isn't available on this server")
    ciphertext = key_hint = provider = model = None
    if body.mode == "own":
        if body.provider is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "choose a provider")
        provider, model = body.provider, body.model
        async with tenant_tx(principal.tenant_id) as s:
            saved = await load_settings(s)
        if body.api_key:
            try:
                ciphertext, key_hint = encrypt(body.api_key.strip()), hint(body.api_key.strip())
            except NotConfigured as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        elif saved.mode == "own" and saved.provider == body.provider and saved.key_ciphertext:
            ciphertext, key_hint = saved.key_ciphertext, saved.key_hint  # keep the key; change only the model
        else:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "paste an API key for this provider")
    async with tenant_tx(principal.tenant_id) as s:
        await s.execute(
            text("""
                INSERT INTO workspace_ai
                    (tenant_id, mode, provider, model, key_ciphertext, key_hint, updated_by)
                VALUES (:t, :mode, :p, :m, :c, :h, :u)
                ON CONFLICT (tenant_id) DO UPDATE SET mode = EXCLUDED.mode, provider = EXCLUDED.provider,
                    model = EXCLUDED.model, key_ciphertext = EXCLUDED.key_ciphertext,
                    key_hint = EXCLUDED.key_hint,
                    updated_by = EXCLUDED.updated_by, updated_at = now()
            """),
            {
                "t": principal.tenant_id,
                "mode": body.mode,
                "p": provider,
                "m": model,
                "c": ciphertext,
                "h": key_hint,
                "u": principal.user_id,
            },
        )
    log.info("workspace.ai_settings", extra={"tenant": str(principal.tenant_id), "mode": body.mode})
