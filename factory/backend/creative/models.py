from typing import Any

from sqlalchemy import ForeignKey, JSON, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from factory.backend.database.base import Base


class CreativeVersion(Base):
    """Per-account immutable Character, Consent or Storyboard document."""
    __tablename__ = "creative_versions"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))


class CreativeReference(Base):
    """Local reference bytes. Never sent to a provider or included in a prompt export."""
    __tablename__ = "creative_references"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    media_type: Mapped[str] = mapped_column(String(16))
    data: Mapped[bytes] = mapped_column(LargeBinary)
