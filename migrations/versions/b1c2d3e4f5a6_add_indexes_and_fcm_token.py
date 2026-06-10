"""add_indexes_and_fcm_token

Revision ID: b1c2d3e4f5a6
Revises: 9cd2e84ba408
Create Date: 2026-06-10 12:00:00.000000

Adds missing indexes on high-frequency filter/FK columns across users, children,
vehicles, routes, trips tables. Also adds fcm_token column to users (required
for FCM push notifications in the 4-level notification ladder).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "9cd2e84ba408"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # users: fcm_token column
    op.add_column("users", sa.Column("fcm_token", sa.String(255), nullable=True))

    # users: indexes on high-frequency filter columns
    op.create_index("ix_users_phone", "users", ["phone"])
    op.create_index("ix_users_school_id", "users", ["school_id"])
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_is_active", "users", ["is_active"])

    # children: indexes
    op.create_index("ix_children_parent_id", "children", ["parent_id"])
    op.create_index("ix_children_vehicle_id", "children", ["vehicle_id"])
    op.create_index("ix_children_school_id", "children", ["school_id"])
    op.create_index("ix_children_is_active", "children", ["is_active"])

    # vehicles: indexes
    op.create_index("ix_vehicles_school_id", "vehicles", ["school_id"])
    op.create_index("ix_vehicles_driver_id", "vehicles", ["driver_id"])
    op.create_index("ix_vehicles_status", "vehicles", ["status"])

    # routes: indexes
    op.create_index("ix_routes_vehicle_id", "routes", ["vehicle_id"])
    op.create_index("ix_routes_school_id", "routes", ["school_id"])
    op.create_index("ix_routes_is_active", "routes", ["is_active"])

    # trips: indexes
    op.create_index("ix_trips_vehicle_id", "trips", ["vehicle_id"])
    op.create_index("ix_trips_route_id", "trips", ["route_id"])
    op.create_index("ix_trips_driver_id", "trips", ["driver_id"])
    op.create_index("ix_trips_status", "trips", ["status"])


def downgrade() -> None:
    op.drop_index("ix_trips_status", table_name="trips")
    op.drop_index("ix_trips_driver_id", table_name="trips")
    op.drop_index("ix_trips_route_id", table_name="trips")
    op.drop_index("ix_trips_vehicle_id", table_name="trips")

    op.drop_index("ix_routes_is_active", table_name="routes")
    op.drop_index("ix_routes_school_id", table_name="routes")
    op.drop_index("ix_routes_vehicle_id", table_name="routes")

    op.drop_index("ix_vehicles_status", table_name="vehicles")
    op.drop_index("ix_vehicles_driver_id", table_name="vehicles")
    op.drop_index("ix_vehicles_school_id", table_name="vehicles")

    op.drop_index("ix_children_is_active", table_name="children")
    op.drop_index("ix_children_school_id", table_name="children")
    op.drop_index("ix_children_vehicle_id", table_name="children")
    op.drop_index("ix_children_parent_id", table_name="children")

    op.drop_index("ix_users_is_active", table_name="users")
    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_school_id", table_name="users")
    op.drop_index("ix_users_phone", table_name="users")

    op.drop_column("users", "fcm_token")
