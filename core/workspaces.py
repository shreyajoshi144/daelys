"""Creating workspaces and adding people to them, without anyone touching the server.

- First-run setup (self-hosted copy): the first visitor creates the only workspace, and then setup closes.
- Signup (hosted): anyone creates a new workspace, rate-limited per address.
- Invites: an owner makes a single-use link with a role; the person who opens it sets their own password.
  Someone removed earlier and invited back keeps their account, so their history stays theirs; this is also
  how an owner resets a forgotten password (free hosting has no email).

Each workspace gets its owner, the agent principal and default policies in one transaction, under RLS.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_sessionmaker, set_tenant, tenant_tx
from core.security import Role, hash_password

INVITE_TTL = timedelta(days=7)
_OPEN_INVITE = """
    SELECT id, role, email FROM invites
    WHERE token_hash = :h AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now()
"""
_OPEN_INVITE_LOCKED = _OPEN_INVITE + " FOR UPDATE"
AGENT_EMAIL = "agent@daelys.internal"


class SlugTaken(Exception):
    pass


class SetupClosed(Exception):
    """A workspace already exists on this self-hosted copy."""


class InviteInvalid(Exception):
    """Unknown, used, revoked or expired, or meant for another email address."""


class AlreadyMember(Exception):
    pass


@dataclass(frozen=True)
class NewAccount:
    tenant_id: UUID
    user_id: UUID


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _create_in(
    session: AsyncSession, tenant_id: UUID, slug: str, name: str, owner_name: str, email: str, password: str
) -> UUID:
    await session.execute(
        text("INSERT INTO tenants (id, slug, name) VALUES (:id, :slug, :name)"),
        {"id": tenant_id, "slug": slug, "name": name},
    )
    owner_id = await _add_user(session, tenant_id, owner_name, email, hash_password(password), Role.owner)
    await _add_user(session, tenant_id, "Daelys Agent", AGENT_EMAIL, None, Role.agent)
    await session.execute(text("INSERT INTO policies (tenant_id) VALUES (:t)"), {"t": tenant_id})
    return owner_id


async def _add_user(
    session: AsyncSession, tenant_id: UUID, name: str, email: str, password_hash: str | None, role: Role
) -> UUID:
    user_id = await session.scalar(
        text("""
            INSERT INTO users (tenant_id, email, display_name, password_hash)
            VALUES (:t, :email, :name, :pw) RETURNING id
        """),
        {"t": tenant_id, "email": email, "name": name, "pw": password_hash},
    )
    await session.execute(
        text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, :r)"),
        {"t": tenant_id, "u": user_id, "r": role.value},
    )
    return UUID(str(user_id))


async def setup_needed() -> bool:
    async with get_sessionmaker()() as s, s.begin():
        return not await s.scalar(text("SELECT EXISTS (SELECT 1 FROM daelys_tenant_ids())"))


async def create_workspace(
    slug: str, name: str, owner_name: str, email: str, password: str, *, first_only: bool = False
) -> NewAccount:
    """`first_only` (self-hosted setup) refuses once any workspace exists; an advisory lock makes two
    simultaneous setups queue, so only one can win."""
    tenant_id = uuid4()
    try:
        async with get_sessionmaker()() as s, s.begin():
            if first_only:
                await s.execute(text("SELECT pg_advisory_xact_lock(hashtext('daelys:first-run-setup'))"))
                if await s.scalar(text("SELECT EXISTS (SELECT 1 FROM daelys_tenant_ids())")):
                    raise SetupClosed()
            await set_tenant(s, tenant_id)
            owner_id = await _create_in(s, tenant_id, slug, name, owner_name, email.lower(), password)
    except IntegrityError as exc:
        if "tenants_slug_key" in str(exc.orig):
            raise SlugTaken() from exc
        raise
    return NewAccount(tenant_id, owner_id)


async def create_invite(tenant_id: UUID, created_by: UUID, role: Role, email: str | None) -> tuple[UUID, str]:
    """Returns (invite id, token). Only the token's hash is stored, so the link can be shown exactly once."""
    token = secrets.token_urlsafe(32)
    async with tenant_tx(tenant_id) as s:
        invite_id = await s.scalar(
            text("""
                INSERT INTO invites (tenant_id, token_hash, role, email, created_by, expires_at)
                VALUES (:t, :h, :r, :e, :u, :x) RETURNING id
            """),
            {
                "t": tenant_id,
                "h": token_hash(token),
                "r": role.value,
                "e": email.lower() if email else None,
                "u": created_by,
                "x": datetime.now(UTC) + INVITE_TTL,
            },
        )
    return UUID(str(invite_id)), token


async def open_invite(session: AsyncSession, token: str, *, lock: bool = False) -> dict[str, Any]:
    row = (
        await session.execute(
            text(_OPEN_INVITE_LOCKED if lock else _OPEN_INVITE),
            {"h": token_hash(token)},
        )
    ).first()
    if row is None:
        raise InviteInvalid()
    return {"id": row.id, "role": row.role, "email": row.email}


async def accept_invite(tenant_id: UUID, token: str, name: str, email: str, password: str) -> NewAccount:
    email = email.lower()
    try:
        async with tenant_tx(tenant_id) as s:
            invite = await open_invite(s, token, lock=True)
            if invite["email"] and invite["email"] != email:
                raise InviteInvalid()
            existing = (
                await s.execute(
                    text("""
                        SELECT u.id, m.id AS membership FROM users u
                        LEFT JOIN memberships m ON m.user_id = u.id WHERE u.email = :e
                    """),
                    {"e": email},
                )
            ).first()
            if existing is not None and existing.membership is not None:
                raise AlreadyMember()
            if existing is None:
                user_id = await _add_user(
                    s, tenant_id, name, email, hash_password(password), Role(invite["role"])
                )
            else:  # removed earlier, invited back: same person, so their history stays theirs
                user_id = existing.id
                await s.execute(
                    text("UPDATE users SET display_name = :n, password_hash = :p WHERE id = :u"),
                    {"n": name, "p": hash_password(password), "u": user_id},
                )
                await s.execute(
                    text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, :r)"),
                    {"t": tenant_id, "u": user_id, "r": invite["role"]},
                )
            await s.execute(
                text("UPDATE invites SET accepted_at = now(), accepted_by = :u WHERE id = :i"),
                {"u": user_id, "i": invite["id"]},
            )
    except IntegrityError as exc:
        raise AlreadyMember() from exc
    return NewAccount(tenant_id, user_id)
