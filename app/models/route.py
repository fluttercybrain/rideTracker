import enum
import uuid

from sqlalchemy import Boolean, Enum as SAEnum, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class RouteDirection(str, enum.Enum):
    AM = "AM"
    PM = "PM"


class Route(Base, TimestampMixin):
    __tablename__ = "routes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    direction: Mapped[RouteDirection] = mapped_column(
        SAEnum(RouteDirection, name="routedirection"), nullable=False
    )
    polyline_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    stop_sequence: Mapped[dict] = mapped_column(JSONB, nullable=False)
    total_km: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    est_duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
