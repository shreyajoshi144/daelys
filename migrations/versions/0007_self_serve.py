"""Self-serve teams: per-workspace AI access (free tier, own key or the deployment's keys) and invite links.

Revision ID: 0007
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

APP_ROLE = "daelys_app"
CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
NEW_TABLES = ["workspace_ai", "invites"]

STATEMENTS = [
    # How a workspace reaches a model. The key is stored encrypted (core/secrets.py); only a hint is readable.
    """CREATE TABLE workspace_ai (
        tenant_id      uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
        mode           text NOT NULL CHECK (mode IN ('deployment', 'free', 'own')),
        provider       text CHECK (provider IN ('anthropic', 'gemini')),
        model          text CHECK (model ~ '^[A-Za-z0-9._:-]{1,80}$'),
        key_ciphertext text,
        key_hint       text,
        updated_by     uuid,
        updated_at     timestamptz NOT NULL DEFAULT now(),
        CHECK ((mode = 'own') = (provider IS NOT NULL AND key_ciphertext IS NOT NULL))
    )""",
    # Single-use invite links. Only a SHA-256 of the token is stored, so a database leak can't be replayed.
    """CREATE TABLE invites (
        id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        token_hash  text NOT NULL UNIQUE,
        role        text NOT NULL CHECK (role IN ('lead', 'member', 'viewer')),
        email       text CHECK (email = lower(email)),
        created_by  uuid NOT NULL,
        created_at  timestamptz NOT NULL DEFAULT now(),
        expires_at  timestamptz NOT NULL,
        accepted_at timestamptz,
        accepted_by uuid,
        revoked_at  timestamptz,
        UNIQUE (tenant_id, id)
    )""",
    "CREATE INDEX ix_invites_tenant ON invites (tenant_id, created_at DESC)",
    # Where a model call's key came from, so usage can be told apart in agent_runs.
    "ALTER TABLE agent_runs ADD COLUMN key_source text CHECK (key_source IN ('deployment', 'free', 'own'))",
]


def upgrade() -> None:
    for stmt in STATEMENTS:
        op.execute(stmt)
    for table in NEW_TABLES:
        op.execute("ALTER TABLE %s ENABLE ROW LEVEL SECURITY" % table)
        op.execute(
            "CREATE POLICY tenant_isolation ON %s USING (tenant_id = %s) WITH CHECK (tenant_id = %s)"
            % (table, CURRENT_TENANT, CURRENT_TENANT)
        )
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON %s TO %s" % (table, APP_ROLE))


def downgrade() -> None:
    op.execute("ALTER TABLE agent_runs DROP COLUMN IF EXISTS key_source")
    for table in reversed(NEW_TABLES):
        op.execute("DROP TABLE IF EXISTS %s" % table)
