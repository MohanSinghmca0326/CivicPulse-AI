"""
db.py
─────
SQLAlchemy 2.x persistence layer for grievance records and ingested citizen requests.

Single module: engine, scoped session factory, and ORM models.
The engine is created once at app startup via init_db() / close_db().
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

from sqlalchemy import (
    DateTime,
    Float,
    Index,
    String,
    Text,
    create_engine,
    event,
    func,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    scoped_session,
    sessionmaker,
)

from app.core.config import settings
from app.models.schemas import (
    CitizenRequest,
    ExtractedEntities,
    GrievanceRecord,
    GrievanceResolutionEvidence,
    GrievanceStatusEnum,
)

logger = logging.getLogger("civicpulse.db")

# ---------------------------------------------------------------------------
# ORM Base & Models
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


class GrievanceRow(Base):
    """1:1 mapping to the GrievanceRecord Pydantic model."""

    __tablename__ = "grievances"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    citizen_request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    region_id: Mapped[str] = mapped_column(String(64), nullable=False)
    citizen_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    citizen_name: Mapped[str] = mapped_column(String(256), default="Anonymous Citizen")
    status: Mapped[str] = mapped_column(String(48), nullable=False, default="OPEN")

    resolution_evidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    ai_confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_validation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    citizen_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    is_synthetic: Mapped[bool] = mapped_column(default=False)
    is_demo: Mapped[bool] = mapped_column(default=False)

    __table_args__ = (
        Index("ix_grievances_status", "status"),
        Index("ix_grievances_region_id", "region_id"),
        Index("ix_grievances_citizen_request_id", "citizen_request_id"),
    )

    def to_pydantic(self) -> GrievanceRecord:
        """Convert ORM row -> Pydantic model."""
        evidence: GrievanceResolutionEvidence | None = None
        if self.resolution_evidence_json:
            evidence = GrievanceResolutionEvidence.model_validate_json(
                self.resolution_evidence_json
            )

        return GrievanceRecord(
            id=self.id,
            citizen_request_id=self.citizen_request_id,
            region_id=self.region_id,
            citizen_user_id=self.citizen_user_id,
            citizen_name=self.citizen_name,
            status=GrievanceStatusEnum(self.status),
            resolution_evidence=evidence,
            ai_confidence_score=self.ai_confidence_score,
            ai_validation_notes=self.ai_validation_notes,
            citizen_feedback=self.citizen_feedback,
            created_at=self.created_at,
            updated_at=self.updated_at,
            verified_at=self.verified_at,
            is_synthetic=self.is_synthetic,
            is_demo=self.is_demo,
        )

    @classmethod
    def from_pydantic(cls, record: GrievanceRecord) -> GrievanceRow:
        """Convert Pydantic model -> ORM row."""
        evidence_json: str | None = None
        if record.resolution_evidence is not None:
            evidence_json = record.resolution_evidence.model_dump_json()

        return cls(
            id=record.id,
            citizen_request_id=record.citizen_request_id,
            region_id=record.region_id,
            citizen_user_id=record.citizen_user_id,
            citizen_name=record.citizen_name,
            status=record.status.value,
            resolution_evidence_json=evidence_json,
            ai_confidence_score=record.ai_confidence_score,
            ai_validation_notes=record.ai_validation_notes,
            citizen_feedback=record.citizen_feedback,
            created_at=record.created_at,
            updated_at=record.updated_at,
            verified_at=record.verified_at,
            is_synthetic=record.is_synthetic,
            is_demo=record.is_demo,
        )


class CitizenRequestRow(Base):
    """1:1 mapping to the CitizenRequest Pydantic model."""

    __tablename__ = "citizen_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    region_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="web")
    language: Mapped[str] = mapped_column(String(32), default="en")
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, default="")
    translated_text: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(64), default="other")
    request_category: Mapped[str] = mapped_column(String(128), default="Other Civic Need")
    subcategory: Mapped[str | None] = mapped_column(String(128), nullable=True)
    urgency: Mapped[str] = mapped_column(String(32), default="MEDIUM")
    processing_status: Mapped[str] = mapped_column(String(32), default="PROCESSED")
    extracted_entities_json: Mapped[str] = mapped_column(Text, default="{}")
    latitude: Mapped[float] = mapped_column(Float, default=0.0)
    longitude: Mapped[float] = mapped_column(Float, default=0.0)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.85)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    is_demo: Mapped[bool] = mapped_column(default=False)

    __table_args__ = (
        Index("ix_citizen_requests_region_id", "region_id"),
    )

    def to_pydantic(self) -> CitizenRequest:
        """Convert ORM row -> Pydantic model."""
        entities = ExtractedEntities.model_validate_json(self.extracted_entities_json)
        return CitizenRequest(
            id=self.id,
            region_id=self.region_id,
            source=self.source,
            language=self.language,
            original_text=self.original_text,
            normalized_text=self.normalized_text,
            translated_text=self.translated_text,
            category=self.category,
            request_category=self.request_category,
            subcategory=self.subcategory,
            urgency=self.urgency,
            processing_status=self.processing_status,
            extracted_entities=entities,
            latitude=self.latitude,
            longitude=self.longitude,
            timestamp=self.timestamp,
            confidence=self.confidence,
            is_synthetic=self.is_synthetic,
            is_demo=self.is_demo,
        )

    @classmethod
    def from_pydantic(cls, req: CitizenRequest) -> CitizenRequestRow:
        """Convert Pydantic model -> ORM row."""
        return cls(
            id=req.id,
            region_id=req.region_id,
            source=req.source,
            language=req.language,
            original_text=req.original_text,
            normalized_text=req.normalized_text,
            translated_text=req.translated_text,
            category=req.category,
            request_category=req.request_category,
            subcategory=req.subcategory,
            urgency=req.urgency,
            processing_status=req.processing_status,
            extracted_entities_json=req.extracted_entities.model_dump_json(),
            latitude=req.latitude,
            longitude=req.longitude,
            timestamp=req.timestamp,
            confidence=req.confidence,
            is_synthetic=req.is_synthetic,
            is_demo=req.is_demo,
        )


# ---------------------------------------------------------------------------
# Engine & Session — created once at startup by init_db()
# ---------------------------------------------------------------------------

_engine = None
_session_factory: scoped_session[Session] | None = None


def _get_database_url() -> str:
    """Return DATABASE_URL from env/settings, defaulting to local SQLite."""
    url = os.environ.get("DATABASE_URL") or getattr(settings, "DATABASE_URL", "") or ""
    if not url or not url.startswith("sqlite"):
        url = "sqlite:///./data/civicpulse.db"
    return url


def _ensure_sqlite_dir(db_url: str) -> None:
    """Ensure parent directory exists for file-backed SQLite URLs."""
    if db_url.startswith("sqlite:///") and not db_url.endswith(":memory:"):
        file_path = db_url[len("sqlite:///") :]
        parent = os.path.dirname(os.path.abspath(file_path))
        if parent:
            os.makedirs(parent, exist_ok=True)


def _set_sqlite_pragmas(dbapi_conn, _connection_record):
    """Set WAL mode and performance pragmas on every new raw connection."""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def init_db(url: str | None = None) -> None:
    """Create the engine, tables, and seed demo data if the table is empty."""
    global _engine, _session_factory

    db_url = url or _get_database_url()
    _ensure_sqlite_dir(db_url)
    logger.info("Initializing SQLite database.")

    _engine = create_engine(
        db_url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False},
    )

    if db_url.startswith("sqlite"):
        event.listen(_engine, "connect", _set_sqlite_pragmas)

    _session_factory = scoped_session(sessionmaker(bind=_engine))
    Base.metadata.create_all(_engine)

    with _session_factory() as session:
        count = session.query(func.count(GrievanceRow.id)).scalar() or 0
        if count == 0:
            _seed_demo_grievances(session)
            session.commit()
            logger.info("Seeded 5 demo grievance records.")
        else:
            logger.info("Grievance table already has %d rows, skipping seed.", count)


def close_db() -> None:
    """Dispose of the engine on shutdown."""
    global _engine, _session_factory
    if _session_factory is not None:
        _session_factory.remove()
        _session_factory = None
    if _engine is not None:
        _engine.dispose()
        _engine = None
        logger.info("Database engine disposed.")


def is_db_initialized() -> bool:
    return _session_factory is not None


def get_session() -> Session:
    """Return the current scoped session. Must be called after init_db()."""
    if _session_factory is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _session_factory()


def remove_session() -> None:
    """Return the thread-local session to the pool."""
    if _session_factory is not None:
        _session_factory.remove()


# ---------------------------------------------------------------------------
# Demo seed (mirrors the original _seed_demo_grievances)
# ---------------------------------------------------------------------------


def _seed_demo_grievances(session: Session) -> None:
    """Insert the 5 canonical demo grievances into an empty table."""
    from datetime import timedelta

    now = datetime.now(UTC)

    demo_records = [
        GrievanceRecord(
            id="GRV-DEMO-0001",
            citizen_request_id="REQ-DEMO-WTR-001",
            region_id="REG-IND-UP-KANP-02",
            citizen_name="Rajesh Kumar",
            citizen_user_id="user_demo_1",
            status=GrievanceStatusEnum.OPEN,
            created_at=now - timedelta(days=5),
            updated_at=now - timedelta(days=5),
            is_demo=True,
        ),
        GrievanceRecord(
            id="GRV-DEMO-0002",
            citizen_request_id="REQ-DEMO-RD-002",
            region_id="REG-IND-MH-PUNE-01",
            citizen_name="Priya Sharma",
            citizen_user_id="user_demo_2",
            status=GrievanceStatusEnum.RESOLVED_PENDING_VERIFICATION,
            resolution_evidence=GrievanceResolutionEvidence(
                original_description="Large pothole on MG Road causing accidents to two-wheelers daily.",
                original_category="roads",
                original_urgency="HIGH",
                original_submitted_at=now - timedelta(days=10),
                resolution_notes=(
                    "Pothole on MG Road has been filled with bituminous concrete mix. "
                    "Road surface leveled and reflective markers installed on both sides. "
                    "Work completed by Public Works Department on 28-Sep-2026."
                ),
                resolved_by_staff_id="STAFF-PWD-MH-042",
                resolved_by_staff_name="Er. Sanjay Patil (PWD Maharashtra)",
                resolution_submitted_at=now - timedelta(days=1),
            ),
            created_at=now - timedelta(days=10),
            updated_at=now - timedelta(days=1),
            is_demo=True,
        ),
        GrievanceRecord(
            id="GRV-DEMO-0003",
            citizen_request_id="REQ-DEMO-WTR-003",
            region_id="REG-IND-AP-VIZ-03",
            citizen_name="Lakshmi Devi",
            citizen_user_id="user_demo_3",
            status=GrievanceStatusEnum.VERIFIED_CLOSED,
            resolution_evidence=GrievanceResolutionEvidence(
                original_description="Broken municipal water pipeline on Krishna Colony causing no water supply for 3 days.",
                original_category="water",
                original_urgency="CRITICAL",
                original_submitted_at=now - timedelta(days=15),
                resolution_notes=(
                    "Burst pipeline section (200mm dia) replaced with new GI pipe over 45 metres. "
                    "Water supply restored to Krishna Colony. Pressure testing completed successfully. "
                    "GWMC crew completed repairs on 25-Sep-2026."
                ),
                resolved_by_staff_id="STAFF-GWMC-AP-007",
                resolved_by_staff_name="Er. Ramana Rao (GWMC Vizag)",
                resolution_submitted_at=now - timedelta(days=3),
            ),
            ai_confidence_score=87.5,
            ai_validation_notes=(
                "High-confidence genuine resolution. Staff notes specifically address the water pipeline "
                "category, include repair dimensions, and reference the original locality. Photographic "
                "evidence strongly corroborates the closure claim."
            ),
            verified_at=now - timedelta(days=2),
            created_at=now - timedelta(days=15),
            updated_at=now - timedelta(days=2),
            is_demo=True,
        ),
        GrievanceRecord(
            id="GRV-DEMO-0004",
            citizen_request_id="REQ-DEMO-ELC-004",
            region_id="REG-IND-UP-KANP-02",
            citizen_name="Mohammed Aslam",
            citizen_user_id="user_demo_4",
            status=GrievanceStatusEnum.REJECTED_REOPENED,
            resolution_evidence=GrievanceResolutionEvidence(
                original_description="Power outages daily 4-8 hours in Kidwai Nagar area. Transformers overloaded.",
                original_category="electricity",
                original_urgency="HIGH",
                original_submitted_at=now - timedelta(days=20),
                resolution_notes="Issue resolved.",
                resolved_by_staff_id="STAFF-UPPCL-001",
                resolved_by_staff_name="UPPCL Field Officer",
                resolution_submitted_at=now - timedelta(days=4),
            ),
            ai_confidence_score=31.0,
            ai_validation_notes=(
                "Suspicious closure flagged. Resolution note is a generic one-word phrase 'Issue resolved' "
                "with no specific action taken, no mention of transformer repair or load balancing, "
                "and no after-image submitted. This does not address the reported electricity outage."
            ),
            citizen_feedback=(
                "The power cuts are still happening! Nothing was actually fixed. The transformer on "
                "Block C is still sparking. Please reopen this complaint."
            ),
            created_at=now - timedelta(days=20),
            updated_at=now - timedelta(days=3),
            is_demo=True,
        ),
        GrievanceRecord(
            id="GRV-DEMO-0005",
            citizen_request_id="REQ-DEMO-SAN-005",
            region_id="REG-IND-WB-KOLKATA-04",
            citizen_name="Anita Ghosh",
            citizen_user_id="user_demo_5",
            status=GrievanceStatusEnum.SUSPICIOUS_CLOSURE,
            resolution_evidence=GrievanceResolutionEvidence(
                original_description="Open sewer drain outside Dum Dum market causing disease outbreak risk.",
                original_category="sanitation",
                original_urgency="CRITICAL",
                original_submitted_at=now - timedelta(days=8),
                resolution_notes="Drain work done.",
                resolved_by_staff_id="STAFF-KMC-SAN-018",
                resolved_by_staff_name="KMC Sanitation Dept",
                resolution_submitted_at=now - timedelta(hours=6),
            ),
            ai_confidence_score=42.0,
            ai_validation_notes=(
                "Suspicious closure detected. Notes are too brief ('Drain work done' — 15 chars), "
                "no specific action described, no after-image provided. "
                "Citizen verification is required before permanent closure."
            ),
            created_at=now - timedelta(days=8),
            updated_at=now - timedelta(hours=6),
            is_demo=True,
        ),
    ]

    for record in demo_records:
        session.add(GrievanceRow.from_pydantic(record))
