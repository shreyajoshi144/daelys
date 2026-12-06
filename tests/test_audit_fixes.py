"""Regression tests for the pre-deployment audit (docs/project-management/PRE_DEPLOYMENT_AUDIT.md)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from core import ai_access
from core.config import get_settings
from core.db import tenant_tx
from core.errors import NotConfigured
from core.security import Principal, Role, issue_token, renewed_token
from tests.conftest import PASSWORD, SeededTenant, auth_headers, make_tenant

DEMO_SLUG = "tiffin-box"


async def with_session(
    client: httpx.AsyncClient, method: str, path: str, token: str, **kw: object
) -> httpx.Response:
    """One request carrying `token` as the session cookie, from a client of its own (no shared cookie jar)."""
    async with httpx.AsyncClient(transport=client._transport, base_url="http://test") as other:
        other.cookies.set("daelys_session", token)
        return await other.request(method, path, **kw)  # type: ignore[arg-type]


@pytest.fixture
async def demo(database: None) -> SeededTenant:
    """The public demo workspace (`tiffin-box`, flagged as a demo)."""
    tenant = await make_tenant(DEMO_SLUG)
    async with tenant_tx(tenant.id) as s:
        await s.execute(text("UPDATE tenants SET is_demo = true"))
    return tenant


# C-1: one click into a public demo
async def test_demo_entry_only_when_public(
    client: httpx.AsyncClient, demo: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "demo_public", False)
    assert (await client.post("/auth/demo")).status_code == 404
    assert (await client.get("/auth/options")).json()["demo_public"] is False

    monkeypatch.setattr(get_settings(), "demo_public", True)
    assert (await client.get("/auth/options")).json()["demo_public"] is True
    entered = await client.post("/auth/demo")
    assert entered.status_code == 204
    me = (await client.get("/auth/session")).json()
    assert (me["role"], me["is_demo"], me["email"]) == ("owner", True, demo.users[Role.owner].email)


# C-2: a demo visitor can't change the team or AI access
async def test_demo_team_and_ai_settings_are_fixed(client: httpx.AsyncClient, demo: SeededTenant) -> None:
    owner = await auth_headers(client, demo, Role.owner)
    members = {m["display_name"]: m["id"] for m in (await client.get("/members", headers=owner)).json()}
    refused = [
        await client.post("/invites", json={"role": "member"}, headers=owner),
        await client.put(f"/members/{members['Member']}/role", json={"role": "viewer"}, headers=owner),
        await client.delete(f"/members/{members['Member']}", headers=owner),
        await client.put("/settings/ai", json={"mode": "deployment"}, headers=owner),
    ]
    assert [r.status_code for r in refused] == [403, 403, 403, 403]
    assert "demo" in refused[0].json()["detail"]
    assert (await client.get("/settings/ai", headers=owner)).json()["locked"] is True


async def test_play_week_2_is_demo_only(
    client: httpx.AsyncClient, demo: SeededTenant, fresh_tenant: SeededTenant
) -> None:
    assert (
        await client.post("/admin/play-week-2", headers=await auth_headers(client, fresh_tenant, Role.owner))
    ).status_code == 403
    demo_owner = await auth_headers(client, demo, Role.owner)
    assert (await client.post("/admin/play-week-2", headers=demo_owner)).status_code == 202
    lead = await auth_headers(client, demo, Role.lead)
    assert (await client.post("/admin/play-week-2", headers=lead)).status_code == 403


# M-1: invite tokens never travel in a URL
async def test_invite_lookup_takes_the_token_in_the_body(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    token = (
        (await client.post("/invites", json={"role": "member"}, headers=owner))
        .json()["path"]
        .rsplit("/", 1)[1]
    )
    assert (await client.get(f"/auth/invites/{fresh_tenant.slug}/{token}")).status_code in (404, 405)
    found = await client.post(
        "/auth/invites/lookup", json={"tenant": fresh_tenant.slug.upper(), "token": token}
    )
    assert found.status_code == 200 and found.json()["role"] == "member"


# M-3: sessions renew while people keep working
def test_renewed_token_only_after_half_its_life() -> None:
    principal = Principal(uuid.uuid4(), uuid.uuid4(), Role.member)
    ttl = timedelta(minutes=get_settings().jwt_ttl_minutes)
    assert renewed_token(issue_token(principal)) is None
    old = issue_token(principal, datetime.now(UTC) - ttl * 0.6)
    assert renewed_token(old) is not None
    assert renewed_token("not-a-token") is None


async def test_middleware_renews_an_old_session_cookie(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    async with tenant_tx(fresh_tenant.id) as s:
        user_id = await s.scalar(
            text("SELECT id FROM users WHERE email = :e"), {"e": fresh_tenant.users[Role.member].email}
        )
    ttl = timedelta(minutes=get_settings().jwt_ttl_minutes)
    old = issue_token(Principal(user_id, fresh_tenant.id, Role.member), datetime.now(UTC) - ttl * 0.6)
    renewed = await with_session(client, "GET", "/auth/me", old)
    assert renewed.status_code == 200 and "daelys_session=" in renewed.headers.get("set-cookie", "")
    fresh = issue_token(Principal(user_id, fresh_tenant.id, Role.member))
    assert "set-cookie" not in (await with_session(client, "GET", "/auth/me", fresh)).headers
    signed_out = await with_session(client, "DELETE", "/auth/session", old, headers={"X-Daelys-CSRF": "1"})
    assert 'daelys_session=""' in signed_out.headers.get("set-cookie", "")  # sign-out isn't undone by renewal


# M-4: no server jargon when AI isn't set up
async def test_ai_not_set_up_message_names_the_next_step(
    fresh_tenant: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    monkeypatch.setattr(get_settings(), "gemini_api_key", None)
    with pytest.raises(NotConfigured) as caught:
        await ai_access.workspace_llm(fresh_tenant.id)
    assert "Settings → AI access" in str(caught.value) and "API_KEY" not in str(caught.value)


# m-3: a signed-out visit isn't an error
async def test_session_status_is_null_when_signed_out(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    signed_out = await client.get("/auth/session")
    assert (signed_out.status_code, signed_out.json()) == (200, None)
    assert (await with_session(client, "GET", "/auth/session", "garbage")).json() is None
    async with httpx.AsyncClient(transport=client._transport, base_url="http://test") as browser:
        await browser.post(
            "/auth/session",
            json={
                "tenant": fresh_tenant.slug,
                "email": fresh_tenant.users[Role.viewer].email,
                "password": PASSWORD,
            },
        )
        assert (await browser.get("/auth/session")).json()["role"] == "viewer"


# m-5: responses are compressed
async def test_static_files_are_gzipped(client: httpx.AsyncClient) -> None:
    resp = await client.get("/vendor/react-dom.production.min.js", headers={"accept-encoding": "gzip"})
    assert resp.headers.get("content-encoding") == "gzip"


# m-7: workspace names are case-insensitive at sign-in
async def test_login_accepts_upper_case_workspace(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    body = {
        "tenant": fresh_tenant.slug.upper(),
        "email": fresh_tenant.users[Role.owner].email,
        "password": PASSWORD,
    }
    assert (await client.post("/auth/login", json=body)).status_code == 200
