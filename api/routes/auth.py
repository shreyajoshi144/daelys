import logging

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import HUMAN_ROLES, SESSION_COOKIE, AnyMember
from api.schemas import LoginRequest, MeOut, TokenResponse
from core.config import get_settings
from core.db import resolve_tenant_slug, tenant_tx
from core.ratelimit import allow
from core.security import InvalidToken, Principal, Role, decode_token, issue_token, verify_password
from rules.engine import tenant_now

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger(__name__)

_INVALID = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request) -> TokenResponse:
    """Bearer token for API clients."""
    token = await _authenticate(body, request)
    return TokenResponse(access_token=token, expires_in=get_settings().jwt_ttl_minutes * 60)


@router.post("/session", status_code=status.HTTP_204_NO_CONTENT)
async def create_session(body: LoginRequest, request: Request, response: Response) -> None:
    """Web app login: the token goes in an httpOnly cookie, so page scripts never see it."""
    set_session_cookie(response, await _authenticate(body, request))


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.jwt_ttl_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


@router.delete("/session", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=MeOut)
async def me(ctx: AnyMember) -> MeOut:
    return await _me(ctx.session, ctx.principal)


@router.get("/session", response_model=MeOut | None)
async def session_status(request: Request) -> MeOut | None:
    """Who is signed in, or null. The web app checks this on load, so a signed-out visit isn't an error."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    try:
        claimed = decode_token(token)
    except InvalidToken:
        return None
    async with tenant_tx(claimed.tenant_id) as session:
        role = await session.scalar(
            text("SELECT role FROM memberships WHERE user_id = :u"), {"u": claimed.user_id}
        )
        if role is None or Role(role) not in HUMAN_ROLES:
            return None
        return await _me(session, Principal(claimed.user_id, claimed.tenant_id, Role(role)))


async def _me(session: AsyncSession, principal: Principal) -> MeOut:
    row = (
        await session.execute(
            text("""
                SELECT u.display_name, u.email, t.name AS tenant_name, t.is_demo
                FROM users u JOIN tenants t ON t.id = u.tenant_id WHERE u.id = :u
            """),
            {"u": principal.user_id},
        )
    ).one()
    return MeOut(
        user_id=principal.user_id,
        display_name=row.display_name,
        email=row.email,
        tenant_name=row.tenant_name,
        role=principal.role.value,
        is_demo=row.is_demo,
        clock_now=await tenant_now(session),
    )


async def _authenticate(body: LoginRequest, request: Request) -> str:
    settings = get_settings()
    email = body.email.lower()
    client_ip = request.client.host if request.client else "unknown"
    limit = settings.login_rate_limit_per_minute
    if not (
        await allow(f"login:ip:{client_ip}", limit)
        and await allow(f"login:acct:{body.tenant}:{email}", limit)
    ):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many login attempts")

    tenant_id = await resolve_tenant_slug(body.tenant)
    if tenant_id is None:
        verify_password(body.password, None)
        raise _INVALID
    async with tenant_tx(tenant_id) as session:
        row = (
            await session.execute(
                text("""
                    SELECT u.id, u.password_hash, m.role
                    FROM users u JOIN memberships m ON m.user_id = u.id
                    WHERE u.email = :email
                """),
                {"email": email},
            )
        ).first()
    if row is None or not verify_password(body.password, row.password_hash) or row.role == Role.agent:
        log.info("auth.login_failed", extra={"tenant": body.tenant, "ip": client_ip})
        raise _INVALID
    return issue_token(Principal(row.id, tenant_id, Role(row.role)))
