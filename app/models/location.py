import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Location(Base):
    """
    Append-only history of GPS fixes for a vehicle.
    Designed for time-series queries — add a TimescaleDB hypertable in Phase 3.
    """

    __tablename__ = "locations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Denormalised string key for fast range queries without a JOIN
    vehicle_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed: Mapped[float | None] = mapped_column(Float, nullable=True)    # m/s
    heading: Mapped[float | None] = mapped_column(Float, nullable=True)  # degrees
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    __table_args__ = (
        # Composite index for "give me the last N fixes for this vehicle"
        Index("ix_location_vehicle_timestamp", "vehicle_id", "timestamp"),
    )
