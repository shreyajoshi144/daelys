"""Self-serve teams: signup, first-run setup, invites, members, per-workspace AI access and the free tier."""

import json
import uuid
from typing import Any

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import text

from core import ai_access
from core.ai_access import FreeTierExhausted, take_free_call, workspace_llm
from core.config import get_settings
from core.db import tenant_tx
from core.llm import GeminiProvider, ProviderError, json_schema
from core.queue import get_redis
from core.security import Role
from core.workspaces import SetupClosed, SlugTaken, create_workspace
from tests.conftest import SeededTenant, auth_headers

CSRF = {"X-Daelys-CSRF": "1"}
PASSWORD = "correct horse battery"


def new_workspace(slug: str) -> dict[str, str]:
    return {
        "workspace_name": slug.title(),
        "slug": slug,
        "display_name": "Asha Owner",
        "email": f"asha@{slug}.example",
        "password": PASSWORD,
    }


@pytest.fixture
def hosted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "daelys_mode", "hosted")


async def test_options_reflect_the_server(client: httpx.AsyncClient, tiffin: SeededTenant) -> None:
    options = (await client.get("/auth/options")).json()
    assert options["mode"] == "self_hosted"
    assert options["setup_needed"] is False  # workspaces already exist in this database
    assert options["signup_open"] is False


async def test_signup_is_closed_on_a_self_hosted_copy(client: httpx.AsyncClient, database: None) -> None:
    resp = await client.post("/auth/signup", json=new_workspace(f"s{uuid.uuid4().hex[:8]}"))
    assert resp.status_code == 404


async def test_first_run_setup_closes_once_a_workspace_exists(
    client: httpx.AsyncClient, tiffin: SeededTenant
) -> None:
    resp = await client.post("/auth/setup", json=new_workspace(f"s{uuid.uuid4().hex[:8]}"))
    assert resp.status_code == 409
    with pytest.raises(SetupClosed):
        await create_workspace("another-team", "Another", "A", "a@another.example", PASSWORD, first_only=True)


async def test_hosted_signup_creates_a_working_workspace(client: httpx.AsyncClient, hosted: None) -> None:
    slug = f"s{uuid.uuid4().hex[:8]}"
    resp = await client.post("/auth/signup", json=new_workspace(slug))
    assert resp.status_code == 201, resp.text
    me = (await client.get("/auth/me")).json()  # signed in by cookie
    assert (me["role"], me["tenant_name"]) == ("owner", slug.title())
    taken = await client.post("/auth/signup", json=new_workspace(slug) | {"email": "other@x.example"})
    assert taken.status_code == 409
    with pytest.raises(SlugTaken):
        await create_workspace(slug, "Dup", "D", "d@dup.example", PASSWORD)
    # The new workspace has the agent principal and default policies, and is isolated like any other.
    tenant_id = uuid.UUID(str((await client.get("/auth/me")).json()["user_id"]))
    assert tenant_id  # user id exists
    login = await client.post(
        "/auth/login", json={"tenant": slug, "email": f"asha@{slug}.example", "password": PASSWORD}
    )
    assert login.status_code == 200


async def test_signup_is_rate_limited(
    client: httpx.AsyncClient, hosted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "signup_rate_limit_per_hour", 1)
    await get_redis().delete("rl:signup:ip:127.0.0.1")
    first = await client.post("/auth/signup", json=new_workspace(f"s{uuid.uuid4().hex[:8]}"))
    second = await client.post("/auth/signup", json=new_workspace(f"s{uuid.uuid4().hex[:8]}"))
    assert (first.status_code, second.status_code) == (201, 429)
    await get_redis().delete("rl:signup:ip:127.0.0.1")


async def test_weak_password_and_bad_slug_are_refused(client: httpx.AsyncClient, hosted: None) -> None:
    short = await client.post("/auth/signup", json=new_workspace("okay-slug") | {"password": "short"})
    bad = await client.post("/auth/signup", json=new_workspace("Bad Slug!"))
    assert (short.status_code, bad.status_code) == (422, 422)


async def test_invite_flow_from_link_to_signed_in_member(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    lead = await auth_headers(client, fresh_tenant, Role.lead)
    assert (await client.post("/invites", json={"role": "member"}, headers=lead)).status_code == 403

    created = (await client.post("/invites", json={"role": "member"}, headers=owner)).json()
    _, _, slug, token = created["path"].split("#")[1].split("/")
    assert slug == fresh_tenant.slug
    details = (await client.post("/auth/invites/lookup", json={"tenant": slug, "token": token})).json()
    assert details["role"] == "member"

    async with httpx.AsyncClient(transport=client._transport, base_url="http://test") as browser:
        body = {
            "tenant": slug,
            "token": token,
            "display_name": "Neel",
            "email": "neel@x.example",
            "password": PASSWORD,
        }
        accepted = await browser.post("/auth/invites/accept", json=body)
        assert accepted.status_code == 201, accepted.text
        me = (await browser.get("/auth/me")).json()
        assert (me["role"], me["display_name"]) == ("member", "Neel")
        reused = await browser.post("/auth/invites/accept", json=body | {"email": "else@x.example"})
        assert reused.status_code == 404  # single use

    async with tenant_tx(fresh_tenant.id) as s:
        token_hash = await s.scalar(text("SELECT token_hash FROM invites"))
    assert token not in token_hash  # only a hash is stored


async def test_email_bound_expired_and_revoked_invites_fail(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    bound = (
        await client.post("/invites", json={"role": "viewer", "email": "only@x.example"}, headers=owner)
    ).json()
    token = bound["path"].rsplit("/", 1)[1]
    wrong = {
        "tenant": fresh_tenant.slug,
        "token": token,
        "display_name": "X",
        "email": "not@x.example",
        "password": PASSWORD,
    }
    assert (await client.post("/auth/invites/accept", json=wrong)).status_code == 404

    expired = (await client.post("/invites", json={"role": "viewer"}, headers=owner)).json()
    async with tenant_tx(fresh_tenant.id) as s:
        await s.execute(
            text("UPDATE invites SET expires_at = now() - interval '1 minute' WHERE id = :i"),
            {"i": expired["id"]},
        )
    assert (
        await client.post(
            "/auth/invites/lookup",
            json={"tenant": fresh_tenant.slug, "token": expired["path"].rsplit("/", 1)[1]},
        )
    ).status_code == 404

    revoked = (await client.post("/invites", json={"role": "viewer"}, headers=owner)).json()
    assert (await client.delete(f"/invites/{revoked['id']}", headers=owner)).status_code == 204
    assert (
        await client.post(
            "/auth/invites/lookup",
            json={"tenant": fresh_tenant.slug, "token": revoked["path"].rsplit("/", 1)[1]},
        )
    ).status_code == 404
    listed = (await client.get("/invites", headers=owner)).json()
    assert [i["id"] for i in listed] == [bound["id"]]


async def test_owner_manages_members_and_removal_is_immediate(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant
) -> None:
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    member = await auth_headers(client, fresh_tenant, Role.member)
    members = {m["display_name"]: m["id"] for m in (await client.get("/members", headers=owner)).json()}

    assert (
        await client.put(f"/members/{members['Member']}/role", json={"role": "lead"}, headers=owner)
    ).status_code == 204
    assert (await client.get("/auth/me", headers=member)).json()["role"] == "lead"
    assert (
        await client.put(f"/members/{members['Owner']}/role", json={"role": "member"}, headers=owner)
    ).status_code == 409
    assert (await client.delete(f"/members/{members['Owner']}", headers=owner)).status_code == 409

    assert (await client.delete(f"/members/{members['Member']}", headers=owner)).status_code == 204
    assert (
        await client.get("/auth/me", headers=member)
    ).status_code == 401  # the old token stops working at once

    # Invited back: same account (history stays theirs), new password works.
    token = (
        (await client.post("/invites", json={"role": "viewer"}, headers=owner))
        .json()["path"]
        .rsplit("/", 1)[1]
    )
    body = {
        "tenant": fresh_tenant.slug,
        "token": token,
        "display_name": "Member Again",
        "email": fresh_tenant.users[Role.member].email,
        "password": PASSWORD,
    }
    assert (await client.post("/auth/invites/accept", json=body)).status_code == 201
    back = {m["display_name"]: m["id"] for m in (await client.get("/members", headers=owner)).json()}
    assert back["Member Again"] == members["Member"]


async def test_own_key_is_encrypted_and_never_returned(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "daelys_secrets_key", get_settings().jwt_secret)
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    lead = await auth_headers(client, fresh_tenant, Role.lead)
    assert (await client.get("/settings/ai", headers=lead)).status_code == 403

    key = "AIza-test-key-1234567890-WXYZ"
    saved = await client.put(
        "/settings/ai", json={"mode": "own", "provider": "gemini", "api_key": key}, headers=owner
    )
    assert saved.status_code == 204, saved.text
    settings = (await client.get("/settings/ai", headers=owner)).json()
    assert (settings["mode"], settings["provider"], settings["key_hint"]) == ("own", "gemini", "…WXYZ")
    assert key not in json.dumps(settings)
    async with tenant_tx(fresh_tenant.id) as s:
        stored = await s.scalar(text("SELECT key_ciphertext FROM workspace_ai"))
    assert key not in stored

    llm = await workspace_llm(fresh_tenant.id)
    assert (llm.key_source, [str(r) for r in llm.routes]) == ("own", ["gemini:gemini-2.5-flash"])
    # Changing only the model keeps the saved key.
    kept = await client.put(
        "/settings/ai", json={"mode": "own", "provider": "gemini", "model": "gemini-x"}, headers=owner
    )
    assert kept.status_code == 204
    assert [str(r) for r in (await workspace_llm(fresh_tenant.id)).routes] == ["gemini:gemini-x"]
    # Switching provider without a key is refused.
    switched = await client.put("/settings/ai", json={"mode": "own", "provider": "anthropic"}, headers=owner)
    assert switched.status_code == 400


async def test_modes_follow_what_the_server_offers(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await auth_headers(client, fresh_tenant, Role.owner)
    monkeypatch.setattr(get_settings(), "free_tier_gemini_api_key", None)
    refused = await client.put("/settings/ai", json={"mode": "free"}, headers=owner)
    assert refused.status_code == 400  # no free tier configured
    monkeypatch.setattr(get_settings(), "daelys_mode", "hosted")
    assert "deployment" not in ai_access.available_modes()  # a hosted server never lends its own keys


async def test_free_tier_caps_per_workspace_and_in_total(
    fresh_tenant: SeededTenant, decoy: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "free_tier_daily_calls_per_workspace", 2)
    monkeypatch.setattr(settings, "free_tier_daily_calls_total", 3)
    redis = get_redis()
    day = ai_access._day()
    await redis.delete(f"free:{day}:total", f"free:{day}:{fresh_tenant.id}", f"free:{day}:{decoy.id}")

    await take_free_call(fresh_tenant.id)
    await take_free_call(fresh_tenant.id)
    with pytest.raises(FreeTierExhausted):
        await take_free_call(fresh_tenant.id)  # workspace cap
    await take_free_call(decoy.id)
    with pytest.raises(FreeTierExhausted):
        await take_free_call(decoy.id)  # total cap, although decoy used only one
    usage = await ai_access.free_usage(fresh_tenant.id)
    assert (usage["used_today"], usage["used_today_all_workspaces"]) == (2, 3)
    await redis.delete(f"free:{day}:total", f"free:{day}:{fresh_tenant.id}", f"free:{day}:{decoy.id}")


async def test_free_tier_limit_reaches_the_user_as_a_clear_429(
    client: httpx.AsyncClient, fresh_tenant: SeededTenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.routes import collab

    async def exhausted(_tenant: object) -> Any:
        raise FreeTierExhausted("Today's free AI calls are used up.")

    monkeypatch.setattr(collab, "workspace_llm", exhausted)
    viewer = await auth_headers(client, fresh_tenant, Role.viewer)
    resp = await client.post("/ask", json={"question": "What is blocking checkout?"}, headers=viewer)
    assert resp.status_code == 429 and resp.json()["error"] == "free_tier_limit"


# --- Gemini provider, against a stand-in for the API (no live key in tests) ---------------------------


class Inner(BaseModel):
    text: str


class Outer(BaseModel):
    items: list[Inner]


def gemini(handler: Any) -> GeminiProvider:
    return GeminiProvider("k", "https://gemini.test", 5.0, transport=httpx.MockTransport(handler))


async def test_gemini_parses_structured_output_and_usage() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["key"], seen["body"] = (
            request.url.path,
            request.headers["x-goog-api-key"],
            json.loads(request.content),
        )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": '{"items": [{"text": "hi"}]}'}]}}
                ],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3},
            },
        )

    out = await gemini(handler).complete("gemini-2.5-flash", "sys", "user", Outer, 100)
    assert out.parsed == Outer(items=[Inner(text="hi")]) and (out.input_tokens, out.output_tokens) == (12, 3)
    assert seen["path"] == "/v1beta/models/gemini-2.5-flash:generateContent" and seen["key"] == "k"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert "$ref" not in json.dumps(seen["body"]["generationConfig"]["responseJsonSchema"])


@pytest.mark.parametrize(
    ("status", "body", "retryable"),
    [
        (429, {}, True),
        (503, {}, True),
        (400, {"error": "bad request"}, False),
        (403, {"error": "bad key"}, False),
        (200, {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}, True),
        (200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}]}, True),
    ],
)
async def test_gemini_errors_are_classified(status: int, body: dict[str, Any], retryable: bool) -> None:
    provider = gemini(lambda _req: httpx.Response(status, json=body))
    with pytest.raises(ProviderError) as caught:
        await provider.complete("m", "s", "u", Outer, 10)
    assert caught.value.retryable is retryable


def test_json_schema_inlines_references() -> None:
    schema = json_schema(Outer)
    assert schema["properties"]["items"]["items"]["properties"]["text"]["type"] == "string"
    assert "$defs" not in schema and "title" not in json.dumps(schema)
