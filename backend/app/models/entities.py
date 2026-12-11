import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


class ProfileType(str, enum.Enum):
    REGISTERED = "REGISTERED"
    SHADOW = "SHADOW"


class RelationshipType(str, enum.Enum):
    FAMILY = "FAMILY"
    CLOSE_FRIEND = "CLOSE_FRIEND"
    FRIEND = "FRIEND"
    COLLEAGUE = "COLLEAGUE"
    SCHOOLMATE = "SCHOOLMATE"
    ACQUAINTANCE = "ACQUAINTANCE"
    FOLLOWER = "FOLLOWER"


RELATIONSHIP_BASE_STRENGTH: dict[RelationshipType, int] = {
    RelationshipType.FAMILY: 95,
    RelationshipType.CLOSE_FRIEND: 90,
    RelationshipType.FRIEND: 75,
    RelationshipType.COLLEAGUE: 70,
    RelationshipType.SCHOOLMATE: 65,
    RelationshipType.ACQUAINTANCE: 40,
    RelationshipType.FOLLOWER: 20,
}


class IntroStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(String(36), primary_key=True, default=_uuid)
    full_name = Column(String(500), nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=True, index=True)
    email = Column(String(255), unique=True, nullable=True, index=True)
    email_hash = Column(String(64), nullable=True, index=True)
    password_hash = Column(String(255), nullable=True)

    profile_type = Column(Enum(ProfileType), default=ProfileType.SHADOW, nullable=False, index=True)
    is_verified = Column(Boolean, default=False, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    is_hidden = Column(Boolean, default=False, nullable=False)
    verification_badges = Column(JSON, default=list, nullable=False)

    # Kimlik eşleştirme sinyalleri
    avatar_url = Column(String(1000), nullable=True)
    social_handles = Column(JSON, default=dict, nullable=False)
    languages = Column(JSON, default=list, nullable=False)
    city = Column(String(120), nullable=True, index=True)
    country = Column(String(120), nullable=True, index=True)

    # Hedefe göre arama alanları
    sector = Column(String(120), nullable=True, index=True)
    company = Column(String(500), nullable=True, index=True)
    job_title = Column(String(500), nullable=True, index=True)
    university = Column(String(500), nullable=True, index=True)
    is_notable = Column(Boolean, default=False, nullable=False)

    # Gizlilik ayarları
    allow_path_visibility = Column(Boolean, default=True, nullable=False)
    allow_intro_requests = Column(Boolean, default=True, nullable=False)
    blocked_user_ids = Column(JSON, default=list, nullable=False)

    # Açık Rıza ve Gerçek İsim Politikası
    consent_graph_processing = Column(Boolean, default=False, nullable=False)
    consent_real_name_policy = Column(Boolean, default=False, nullable=False)
    consent_timestamp = Column(DateTime(timezone=True), nullable=True)

    created_by_id = Column(String(36), ForeignKey("profiles.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("source_id", "target_id", name="uq_connection_pair"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    source_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)

    platforms = Column(JSON, default=lambda: ["manual"], nullable=False)
    relationship_type = Column(Enum(RelationshipType), default=RelationshipType.ACQUAINTANCE, nullable=False)
    base_strength = Column(Integer, default=40, nullable=False)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    source = relationship("Profile", foreign_keys=[source_id])
    target = relationship("Profile", foreign_keys=[target_id])


class IntroRequest(Base):
    __tablename__ = "intro_requests"

    id = Column(String(36), primary_key=True, default=_uuid)
    requester_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)

    path_node_ids = Column(JSON, nullable=False)
    current_step_index = Column(Integer, default=1, nullable=False)
    current_approver_id = Column(String(36), ForeignKey("profiles.id"), nullable=True, index=True)

    status = Column(Enum(IntroStatus), default=IntroStatus.PENDING, nullable=False, index=True)
    message = Column(Text, nullable=False)
    approvals = Column(JSON, default=list, nullable=False)

    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class ConnectedAccount(Base):
    __tablename__ = "connected_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "platform", name="uq_user_platform"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(40), nullable=False)  # linkedin, instagram, facebook, x
    handle = Column(String(200), nullable=False)
    shared_scopes = Column(JSON, default=lambda: ["connections", "basic_profile"], nullable=False)
    is_connected = Column(Boolean, default=True, nullable=False)
    last_synced_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class UserReport(Base):
    __tablename__ = "user_reports"

    id = Column(String(36), primary_key=True, default=_uuid)
    reporter_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    reported_user_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    event_type = Column(String(50), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True, index=True)
    country = Column(String(120), nullable=True, index=True)
    city = Column(String(120), nullable=True, index=True)
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class SyncJob(Base):
    """Otomatik sosyal medya bağlantı senkronizasyon işlerinin takibi."""
    __tablename__ = "sync_jobs"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(40), nullable=False, index=True)
    method = Column(String(40), nullable=False, default="direct_api")  # direct_api | browser_extension
    handle = Column(String(200), nullable=True)
    status = Column(String(30), nullable=False, default="RUNNING")  # RUNNING | COMPLETED | FAILED
    total_fetched = Column(Integer, default=0, nullable=False)
    created_shadows = Column(Integer, default=0, nullable=False)
    matched_existing = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
