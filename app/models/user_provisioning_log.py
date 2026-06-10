import enum
import uuid

from sqlalchemy import Enum as SAEnum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class ProvisioningAction(str, enum.Enum):
    created = "created"
    updated = "updated"
    suspended = "suspended"
    deleted = "deleted"
    password_reset = "password_reset"


class ActorRole(str, enum.Enum):
    super_admin = "super_admin"
    school_admin = "school_admin"


class UserProvisioningLog(Base, TimestampMixin):
    __tablename__ = "user_provisioning_log"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    action: Mapped[ProvisioningAction] = mapped_column(
        SAEnum(ProvisioningAction, name="provisioningaction"), nullable=False
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_role: Mapped[ActorRole] = mapped_column(
        SAEnum(ActorRole, name="actorrole"), nullable=False
    )
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    target_role: Mapped[str | None] = mapped_column(String(50), nullable=True)
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id"), nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
