"""Additive V3 review models; not registered or migrated into a live database."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.session import Base
from app.helpers import now, uuid4

class LifesaverPregnancyEpisode(Base):
    __tablename__ = "lifesaver_pregnancy_episodes"
    __table_args__ = (Index("ix_lifesaver_pregnancy_org_profile", "organization_id", "maternal_profile_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    maternal_profile_id: Mapped[str] = mapped_column(ForeignKey("lifesaver_profiles.id"), nullable=False)
    estimated_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date_source: Mapped[str] = mapped_column(String(32), default="unverified")
    status: Mapped[str] = mapped_column(String(32), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class LifesaverNewbornRecord(Base):
    __tablename__ = "lifesaver_newborn_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "newborn_profile_id", name="uq_lifesaver_newborn_org_profile"),
        Index("ix_lifesaver_newborn_org_episode", "organization_id", "pregnancy_episode_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    pregnancy_episode_id: Mapped[str] = mapped_column(ForeignKey("lifesaver_pregnancy_episodes.id"), nullable=False)
    newborn_profile_id: Mapped[str] = mapped_column(ForeignKey("lifesaver_profiles.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

# Relationships do not grant access. Service-level tenant checks, distinct
# subject identities, guardian verification and consent are required before
# registration, migration, or exposure through any endpoint.
