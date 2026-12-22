"""
grievance_store.py
──────────────────
Persistent grievance store backed by SQLAlchemy/SQLite.

Public API is unchanged from the original in-memory implementation:
  create_grievance, get_grievance, get_grievance_by_request_id,
  list_grievances, update_grievance.

All DB access goes through the scoped session created by app.db.init_db().
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from app.db import GrievanceRow, get_session, remove_session
from app.models.schemas import GrievanceRecord, GrievanceStatusEnum

logger = logging.getLogger("civicpulse.grievance_store")


def create_grievance(
    citizen_request_id: str,
    region_id: str,
    citizen_name: str = "Anonymous Citizen",
    citizen_user_id: str | None = None,
) -> GrievanceRecord:
    """
    Bootstrap a new GrievanceRecord from an existing CitizenRequest.
    Call this when a citizen first submits a complaint so the grievance
    lifecycle tracking starts at OPEN.
    """
    grievance = GrievanceRecord(
        id=f"GRV-{uuid.uuid4().hex[:8].upper()}",
        citizen_request_id=citizen_request_id,
        region_id=region_id,
        citizen_user_id=citizen_user_id,
        citizen_name=citizen_name,
        status=GrievanceStatusEnum.OPEN,
    )
    session = get_session()
    try:
        session.add(GrievanceRow.from_pydantic(grievance))
        session.commit()
    except Exception:
        session.rollback()
        logger.error("Database operation failed while creating grievance.")
        raise
    finally:
        remove_session()
    return grievance


def get_grievance(grievance_id: str) -> GrievanceRecord | None:
    session = get_session()
    try:
        row = session.get(GrievanceRow, grievance_id)
        return row.to_pydantic() if row is not None else None
    finally:
        remove_session()


def get_grievance_by_request_id(citizen_request_id: str) -> GrievanceRecord | None:
    session = get_session()
    try:
        row = (
            session.query(GrievanceRow)
            .filter(GrievanceRow.citizen_request_id == citizen_request_id)
            .first()
        )
        return row.to_pydantic() if row is not None else None
    finally:
        remove_session()


def list_grievances(
    status: GrievanceStatusEnum | None = None,
    region_id: str | None = None,
) -> list[GrievanceRecord]:
    session = get_session()
    try:
        query = session.query(GrievanceRow)
        if status:
            query = query.filter(GrievanceRow.status == status.value)
        if region_id:
            query = query.filter(GrievanceRow.region_id == region_id)
        query = query.order_by(GrievanceRow.updated_at.desc())
        return [row.to_pydantic() for row in query.all()]
    finally:
        remove_session()


def update_grievance(grievance: GrievanceRecord) -> GrievanceRecord:
    """Persist an updated grievance record (upsert by id)."""
    grievance.updated_at = datetime.now(UTC)
    session = get_session()
    try:
        row = session.get(GrievanceRow, grievance.id)
        if row is None:
            session.add(GrievanceRow.from_pydantic(grievance))
        else:
            new_row = GrievanceRow.from_pydantic(grievance)
            row.citizen_request_id = new_row.citizen_request_id
            row.region_id = new_row.region_id
            row.citizen_user_id = new_row.citizen_user_id
            row.citizen_name = new_row.citizen_name
            row.status = new_row.status
            row.resolution_evidence_json = new_row.resolution_evidence_json
            row.ai_confidence_score = new_row.ai_confidence_score
            row.ai_validation_notes = new_row.ai_validation_notes
            row.citizen_feedback = new_row.citizen_feedback
            row.created_at = new_row.created_at
            row.updated_at = new_row.updated_at
            row.verified_at = new_row.verified_at
            row.is_synthetic = new_row.is_synthetic
            row.is_demo = new_row.is_demo
        session.commit()
    except Exception:
        session.rollback()
        logger.error("Database operation failed while updating grievance.")
        raise
    finally:
        remove_session()
    return grievance
