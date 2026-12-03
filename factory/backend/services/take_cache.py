"""Reuse verified silent segments from completed assembly jobs in this account."""
from time import perf_counter

from sqlalchemy import func, select, true

from factory.backend.core.ids import sha256_hex
from factory.backend.creative.models import CreativeReference
from factory.backend.database.models import Job


class TakeCache:
    def __init__(self, engine, account, job_id, stage):
        self.engine, self.account, self.job_id, self.stage = engine, account, job_id, stage
        self.pending = {}
        self.events = []

    def restore(self, key, path):
        segments = func.json_each(Job.result, "$.segments").table_valued("value")
        query = (select(Job.id, CreativeReference.data, CreativeReference.digest)
                 .select_from(Job).join(segments, true())
                 .join(CreativeReference, CreativeReference.digest == func.json_extract(segments.c.value, "$.sha256"))
                 .where(Job.account_id == self.account, CreativeReference.account_id == self.account,
                        Job.stage == self.stage, Job.state == "COMPLETED", CreativeReference.media_type == "video/mp4",
                        func.json_extract(segments.c.value, "$.key") == key).limit(1))
        with self.engine.connect() as conn:
            row = conn.execute(query).one_or_none()
        if row and row.digest == sha256_hex(row.data):
            path.write_bytes(row.data)
            return row.id
        return None

    def record(self, frame, key, path, producer, started):
        blob = path.read_bytes()
        digest = sha256_hex(blob)
        if producer is None:
            self.pending[digest] = blob
        self.events.append({"scene_id": frame["scene_id"], "key": key, "sha256": digest,
                            "source_sha256": frame["sha256"], "action": "reuse" if producer else "encode",
                            "read_from_job": producer, "job_id": self.job_id,
                            "elapsed_ms": round((perf_counter()-started)*1000, 2)})

    def persist(self, conn):
        table = CreativeReference.__table__
        for digest, blob in self.pending.items():
            where = (table.c.account_id == self.account, table.c.digest == digest)
            existing = conn.scalar(select(table.c.data).where(*where))
            if existing is None:
                conn.execute(table.insert().values(account_id=self.account, digest=digest, data=blob, media_type="video/mp4"))
            elif existing != blob:
                conn.execute(table.update().where(*where).values(data=blob, media_type="video/mp4"))
