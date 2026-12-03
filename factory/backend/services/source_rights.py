"""Read and revise one account-owned local source; no jobs, creative approvals or provider calls."""
from typing import Any

from sqlalchemy import Connection, Engine, RowMapping, select

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, SourceRightsHistory
from factory.backend.pipeline import ingest
from factory.backend.pipeline.rights_history import retain_current
from factory.backend.services import audit

source = Artifact.__table__
history = SourceRightsHistory.__table__


def _current(conn: Connection, account: str, source_id: str) -> RowMapping:
    row = conn.execute(select(source).where(source.c.account_id == account, source.c.id == source_id,
                                            source.c.artifact_class == "SOURCE_LOCAL")).mappings().one_or_none()
    if row is None:
        raise ingest.IngestError("SOURCE_NOT_FOUND", "Source not found for this account.", 404)
    return row


def _view(source_id: str, row: RowMapping) -> dict[str, Any]:
    return {"source_artifact_id": source_id, "version": row["rights_version"], "class": row["rights_class"],
            "basis": row["rights_basis"], "evidence_note": row["rights_evidence_note"],
            "attested_by": row["rights_attested_by"], "attested_at": row["rights_attested_at"].isoformat()}


def read(engine: Engine, account: str, source_id: str, version: int | None = None) -> dict[str, Any]:
    with engine.connect() as conn:
        row = _current(conn, account, source_id)
        if version is not None and version != row["rights_version"]:
            row = conn.execute(select(history).where(history.c.source_artifact_id == source_id,
                                                     history.c.rights_version == version)).mappings().one_or_none()
            if row is None:
                raise ingest.IngestError("RIGHTS_VERSION_NOT_FOUND", "No retained attestation for this version.", 404)
        return _view(source_id, row)


def revise(engine: Engine, account: str, source_id: str, *, expected_version: int,
           rights_class: str, basis: str | None, evidence_note: str | None, actor: str) -> dict[str, Any]:
    audit.check_person(actor)
    with write_transaction(engine) as conn:
        row = _current(conn, account, source_id)
        if row["rights_version"] != expected_version:
            raise ingest.IngestError("RIGHTS_VERSION_CONFLICT", "The source rights changed; read the current record.")
        new = ingest.check_attestation(rights_class, basis, evidence_note)
        if (new.rights_class, new.basis, new.evidence_note) == (
                row["rights_class"], row["rights_basis"], row["rights_evidence_note"]):
            return _view(source_id, row)
        retain_current(conn, account, source_id, expected_version)
        now = utcnow()
        fresh = conn.execute(source.update().where(source.c.id == source_id, source.c.account_id == account,
                                                   source.c.rights_version == expected_version)
                             .values(rights_version=expected_version + 1, rights_class=new.rights_class,
                                     rights_basis=new.basis, rights_evidence_note=new.evidence_note,
                                     rights_attested_at=now, rights_attested_by=actor, updated_at=now)
                             .returning(*source.c)).mappings().one()
        audit.record(conn, actor=actor, action="rights.revised", entity_type="artifact", entity_id=source_id,
                     detail={"account_id": account, "previous_version": expected_version,
                             "version": fresh["rights_version"], "previous_class": row["rights_class"],
                             "class": new.rights_class})
        return _view(source_id, fresh)
