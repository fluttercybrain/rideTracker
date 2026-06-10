"""add_missing_vehicle_route_columns

Revision ID: 8a995c310371
Revises: 9cd2e84ba408
Create Date: 2026-05-08 15:39:12.300178

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8a995c310371'
down_revision: Union[str, None] = '9cd2e84ba408'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # ── Get first school id for backfilling existing rows ─────────────────────
    row = conn.execute(sa.text("SELECT id FROM schools LIMIT 1")).fetchone()
    default_school_id = str(row[0]) if row else None

    # ── ROUTES ────────────────────────────────────────────────────────────────
    # Create enum type explicitly before using it in column definition
    conn.execute(sa.text(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'routedirection') "
        "THEN CREATE TYPE routedirection AS ENUM ('AM', 'PM'); END IF; END $$"
    ))

    # Add new columns as nullable first
    op.add_column('routes', sa.Column('school_id', sa.UUID(), nullable=True))
    op.add_column('routes', sa.Column('direction',
        sa.Enum('AM', 'PM', name='routedirection', create_type=False), nullable=True))
    op.add_column('routes', sa.Column('polyline_json',
        postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('routes', sa.Column('stop_sequence',
        postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('routes', sa.Column('total_km', sa.Numeric(precision=6, scale=2), nullable=True))
    op.add_column('routes', sa.Column('est_duration_min', sa.Integer(), nullable=True))

    # Backfill: copy waypoints → stop_sequence, set defaults for other columns
    if default_school_id:
        conn.execute(sa.text(
            "UPDATE routes SET school_id = :sid, direction = 'AM', "
            "polyline_json = '[]'::jsonb, "
            "stop_sequence = COALESCE(waypoints, '[]'::jsonb) "
            "WHERE school_id IS NULL"
        ), {"sid": default_school_id})
    else:
        conn.execute(sa.text(
            "UPDATE routes SET direction = 'AM', "
            "polyline_json = '[]'::jsonb, "
            "stop_sequence = COALESCE(waypoints, '[]'::jsonb) "
            "WHERE direction IS NULL"
        ))

    # Make NOT NULL after backfill
    op.alter_column('routes', 'direction', nullable=False)
    op.alter_column('routes', 'polyline_json', nullable=False)
    op.alter_column('routes', 'stop_sequence', nullable=False)
    if default_school_id:
        op.alter_column('routes', 'school_id', nullable=False)

    # Fix vehicle_id FK (add RESTRICT, was SET NULL)
    op.drop_constraint('routes_vehicle_id_fkey', 'routes', type_='foreignkey')
    op.create_foreign_key(None, 'routes', 'vehicles', ['vehicle_id'], ['id'], ondelete='RESTRICT')
    if default_school_id:
        op.create_foreign_key(None, 'routes', 'schools', ['school_id'], ['id'])

    # Resize name column
    op.alter_column('routes', 'name',
        existing_type=sa.VARCHAR(length=255), type_=sa.String(length=100),
        existing_nullable=False)

    # Drop old columns
    op.drop_column('routes', 'description')
    op.drop_column('routes', 'waypoints')

    # ── VEHICLES ──────────────────────────────────────────────────────────────
    op.add_column('vehicles', sa.Column('school_id', sa.UUID(), nullable=True))
    op.add_column('vehicles', sa.Column('number_plate', sa.String(length=20), nullable=True))

    # Backfill number_plate from license_plate
    conn.execute(sa.text(
        "UPDATE vehicles SET number_plate = license_plate WHERE number_plate IS NULL"
    ))
    if default_school_id:
        conn.execute(sa.text(
            "UPDATE vehicles SET school_id = :sid WHERE school_id IS NULL"
        ), {"sid": default_school_id})

    # Add unique constraint on number_plate
    op.create_unique_constraint(None, 'vehicles', ['number_plate'])

    if default_school_id:
        op.alter_column('vehicles', 'school_id', nullable=False)
        op.create_foreign_key(None, 'vehicles', 'schools', ['school_id'], ['id'])

    # Drop old columns
    op.drop_constraint('vehicles_license_plate_key', 'vehicles', type_='unique')
    op.drop_column('vehicles', 'license_plate')
    op.drop_column('vehicles', 'is_active')


def downgrade() -> None:
    # ── VEHICLES ──────────────────────────────────────────────────────────────
    op.add_column('vehicles', sa.Column('license_plate', sa.VARCHAR(length=20),
        autoincrement=False, nullable=True))
    op.add_column('vehicles', sa.Column('is_active', sa.BOOLEAN(),
        autoincrement=False, server_default=sa.text('true'), nullable=False))
    op.execute(sa.text("UPDATE vehicles SET license_plate = number_plate"))
    op.drop_constraint(None, 'vehicles', type_='foreignkey')
    op.drop_constraint(None, 'vehicles', type_='unique')
    op.create_unique_constraint('vehicles_license_plate_key', 'vehicles', ['license_plate'])
    op.drop_column('vehicles', 'number_plate')
    op.drop_column('vehicles', 'school_id')

    # ── ROUTES ────────────────────────────────────────────────────────────────
    op.add_column('routes', sa.Column('waypoints',
        postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True))
    op.add_column('routes', sa.Column('description', sa.TEXT(),
        autoincrement=False, nullable=True))
    op.execute(sa.text("UPDATE routes SET waypoints = stop_sequence"))
    op.drop_constraint(None, 'routes', type_='foreignkey')
    op.drop_constraint(None, 'routes', type_='foreignkey')
    op.create_foreign_key('routes_vehicle_id_fkey', 'routes', 'vehicles',
        ['vehicle_id'], ['id'], ondelete='SET NULL')
    op.alter_column('routes', 'name',
        existing_type=sa.String(length=100), type_=sa.VARCHAR(length=255),
        existing_nullable=False)
    op.drop_column('routes', 'est_duration_min')
    op.drop_column('routes', 'total_km')
    op.drop_column('routes', 'stop_sequence')
    op.drop_column('routes', 'polyline_json')
    op.drop_column('routes', 'direction')
    op.drop_column('routes', 'school_id')
    op.execute(sa.text("DROP TYPE IF EXISTS routedirection"))
