"""sdlc_v1_1_provisioning

Revision ID: a2b3c4d5e6f7
Revises: 7d479bc030a0
Create Date: 2026-05-06 12:00:00.000000

Adds super_admins, schools, admin_invitations, user_provisioning_log tables;
updates userrole enum to school_admin/driver/parent/vehicle_owner;
adds new columns to users.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "7d479bc030a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(conn, name: str) -> bool:
    result = conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name=:name)"
        ),
        {"name": name},
    )
    return result.scalar()


def _column_exists(conn, table: str, column: str) -> bool:
    result = conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=:t AND column_name=:c)"
        ),
        {"t": table, "c": column},
    )
    return result.scalar()


def _enum_value_exists(conn, enum_name: str, value: str) -> bool:
    result = conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid "
            "WHERE t.typname=:enum AND e.enumlabel=:val)"
        ),
        {"enum": enum_name, "val": value},
    )
    return result.scalar()


def upgrade() -> None:
    conn = op.get_bind()

    # ── 1. super_admins ───────────────────────────────────────────────────────
    if not _table_exists(conn, "super_admins"):
        op.create_table(
            "super_admins",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("email", sa.String(150), unique=True, nullable=False),
            sa.Column("password_hash", sa.Text, nullable=False),
            sa.Column("phone", sa.String(20), nullable=True),
            sa.Column("is_active", sa.Boolean, default=True, nullable=False),
            sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_index("ix_super_admins_email", "super_admins", ["email"], unique=True)
        op.create_foreign_key(
            "super_admins_created_by_fkey", "super_admins", "super_admins",
            ["created_by"], ["id"]
        )

    # ── 2. schools ────────────────────────────────────────────────────────────
    if not _table_exists(conn, "schools"):
        op.create_table(
            "schools",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("name", sa.String(150), nullable=False),
            sa.Column("address", sa.Text, nullable=False),
            sa.Column("city", sa.String(80), nullable=False),
            sa.Column("super_admin_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("admin_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("is_active", sa.Boolean, default=True, nullable=False),
            sa.Column("features", postgresql.JSONB, default={}, nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_foreign_key(
            "schools_super_admin_id_fkey", "schools", "super_admins",
            ["super_admin_id"], ["id"]
        )
        op.create_foreign_key(
            "schools_admin_id_fkey", "schools", "users",
            ["admin_id"], ["id"]
        )

    # ── 3. userrole enum ──────────────────────────────────────────────────────
    new_vals = [v for v in ("school_admin", "vehicle_owner") if not _enum_value_exists(conn, "userrole", v)]
    for val in new_vals:
        conn.execute(sa.text(f"ALTER TYPE userrole ADD VALUE '{val}'"))
    if new_vals:
        # PostgreSQL requires a COMMIT before new enum values can be used in DML
        conn.execute(sa.text("COMMIT"))

    # ── 4. Migrate existing users: admin → school_admin ───────────────────────
    conn.execute(
        sa.text("UPDATE users SET role = 'school_admin' WHERE role = 'admin'")
    )

    # ── 5. Migrate superadmin users → super_admins table ─────────────────────
    result = conn.execute(
        sa.text("SELECT id, email, full_name, hashed_password, phone FROM users WHERE role = 'superadmin'")
    )
    superadmin_rows = result.fetchall()
    for row in superadmin_rows:
        existing = conn.execute(
            sa.text("SELECT id FROM super_admins WHERE email = :email"),
            {"email": row.email},
        ).fetchone()
        if not existing:
            conn.execute(
                sa.text(
                    "INSERT INTO super_admins (id, name, email, password_hash, phone, is_active) "
                    "VALUES (:id, :name, :email, :hash, :phone, true)"
                ),
                {
                    "id": row.id,
                    "name": row.full_name,
                    "email": row.email,
                    "hash": row.hashed_password,
                    "phone": row.phone,
                },
            )
    conn.execute(sa.text("DELETE FROM users WHERE role = 'superadmin'"))

    # ── 6. New columns on users ───────────────────────────────────────────────
    if not _column_exists(conn, "users", "school_id"):
        op.add_column("users", sa.Column(
            "school_id", postgresql.UUID(as_uuid=True), nullable=True
        ))
        op.create_foreign_key(
            "users_school_id_fkey", "users", "schools", ["school_id"], ["id"]
        )

    if not _column_exists(conn, "users", "provisioned_by"):
        op.add_column("users", sa.Column(
            "provisioned_by", postgresql.UUID(as_uuid=True), nullable=True
        ))

    if not _column_exists(conn, "users", "provisioned_role"):
        conn.execute(
            sa.text(
                "DO $$ BEGIN "
                "  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname='provisionedby') THEN "
                "    CREATE TYPE provisionedby AS ENUM ('super_admin', 'school_admin'); "
                "  END IF; "
                "END $$"
            )
        )
        op.add_column("users", sa.Column(
            "provisioned_role",
            sa.Enum("super_admin", "school_admin", name="provisionedby"),
            nullable=True,
        ))

    for col in ("invited_at", "first_login_at", "last_login_at"):
        if not _column_exists(conn, "users", col):
            op.add_column("users", sa.Column(
                col, sa.DateTime(timezone=True), nullable=True
            ))

    # ── 7. Make email nullable ─────────────────────────────────────────────────
    op.alter_column("users", "email", nullable=True)

    # ── 8. admin_invitations ──────────────────────────────────────────────────
    if not _table_exists(conn, "admin_invitations"):
        conn.execute(
            sa.text(
                "DO $$ BEGIN "
                "  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname='invitationstatus') THEN "
                "    CREATE TYPE invitationstatus AS ENUM ('invited','accepted','expired','revoked'); "
                "  END IF; "
                "END $$"
            )
        )
        op.create_table(
            "admin_invitations",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("invited_email", sa.String(150), nullable=False),
            sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("invited_by", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("token_hash", sa.Text, unique=True, nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "status",
                sa.Enum("invited", "accepted", "expired", "revoked", name="invitationstatus"),
                nullable=False,
                server_default="invited",
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_foreign_key(
            "admin_invitations_school_id_fkey", "admin_invitations", "schools",
            ["school_id"], ["id"]
        )
        op.create_foreign_key(
            "admin_invitations_invited_by_fkey", "admin_invitations", "super_admins",
            ["invited_by"], ["id"]
        )

    # ── 9. user_provisioning_log ──────────────────────────────────────────────
    if not _table_exists(conn, "user_provisioning_log"):
        conn.execute(
            sa.text(
                "DO $$ BEGIN "
                "  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname='provisioningaction') THEN "
                "    CREATE TYPE provisioningaction AS ENUM "
                "    ('created','updated','suspended','deleted','password_reset'); "
                "  END IF; "
                "END $$"
            )
        )
        conn.execute(
            sa.text(
                "DO $$ BEGIN "
                "  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname='actorrole') THEN "
                "    CREATE TYPE actorrole AS ENUM ('super_admin','school_admin'); "
                "  END IF; "
                "END $$"
            )
        )
        op.create_table(
            "user_provisioning_log",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "action",
                sa.Enum(
                    "created", "updated", "suspended", "deleted", "password_reset",
                    name="provisioningaction",
                ),
                nullable=False,
            ),
            sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column(
                "actor_role",
                sa.Enum("super_admin", "school_admin", name="actorrole"),
                nullable=False,
            ),
            sa.Column("target_user_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("target_role", sa.String(50), nullable=True),
            sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("ip_address", sa.String(45), nullable=True),
            sa.Column("notes", sa.Text, nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.create_foreign_key(
            "user_provisioning_log_target_user_id_fkey",
            "user_provisioning_log", "users", ["target_user_id"], ["id"]
        )
        op.create_foreign_key(
            "user_provisioning_log_school_id_fkey",
            "user_provisioning_log", "schools", ["school_id"], ["id"]
        )


def downgrade() -> None:
    pass
