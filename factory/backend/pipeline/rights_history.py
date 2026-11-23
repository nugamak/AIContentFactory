"""Retain exactly the current evidence before changing its version in a caller-owned write transaction."""
from sqlalchemy import Connection, insert, select

from factory.backend.database.models import Artifact, SourceRightsHistory

FIELDS = ("rights_version", "rights_class", "rights_basis", "rights_evidence_note", "rights_attested_by", "rights_attested_at")


def retain_current(conn: Connection, account_id: str, source_id: str, version: int) -> None:
    source = Artifact.__table__
    attestation = select(source.c.id, *(source.c[name] for name in FIELDS)).where(
        source.c.id == source_id, source.c.account_id == account_id, source.c.artifact_class == "SOURCE_LOCAL",
        source.c.rights_version == version)
    conn.execute(insert(SourceRightsHistory.__table__).from_select(("source_artifact_id", *FIELDS), attestation))
