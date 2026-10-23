"""A worker process for the S1.2c-B exit tests: ``python native_exit_driver.py <stage> <teardown-marker>``.

It runs ONE job of ``stage`` through the real ``runner.Worker`` loop with a stub handler (no ASR runtime is loaded),
then ends exactly as the runner's ``main`` does (``runner.finish``). An ``atexit`` hook writes the marker file, so the
file exists only if the interpreter tore itself down."""

from __future__ import annotations

import atexit
import sys
from pathlib import Path

from factory.backend.core.logging import configure_logging
from factory.backend.database.base import make_engine
from factory.backend.jobs.states import ResourceClass
from factory.backend.settings import get_settings
from factory.backend.workers import runner
from factory.backend.workers.power import NullGuard


def main(stage: str, teardown_marker: str) -> int:
    atexit.register(lambda: Path(teardown_marker).write_text("teardown", encoding="utf-8"))
    settings = get_settings()
    configure_logging(settings.logs_dir, settings.log_level, filename="native-exit.jsonl")
    engine = make_engine(settings.db_url)
    try:
        worker = runner.Worker(settings, engine, ResourceClass.CPU, max_jobs=1,
                               handlers={stage: lambda ctx: {"ran": ctx.lease.stage}}, sleep_guard=NullGuard())
        code = worker.run()
    finally:
        engine.dispose()
    return runner.finish(worker, code)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
