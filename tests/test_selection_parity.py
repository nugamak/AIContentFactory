"""S1.3-A: the TRANSCRIPT producer key that s1.select will look for (DECISIONS S1.3-KEYHELPER) equals the key the real
s1.transcribe stage stores, so the selection input is found by identity and never as "the latest TRANSCRIPT".

The stage is run exactly as ``test_pipeline_transcribe`` runs it (stub engine, real queue, real artifact rows); only the
expectation is computed by ``selection.transcript_view.expected_transcript_key``, which re-derives the key from the run's
pin without touching ``pipeline.transcribe``."""

from __future__ import annotations

from test_pipeline_transcribe import CPU_SNAPSHOT, deps, source_of, speaking, staged, transcripts
from test_pipeline_transcribe import env as transcribe_env

from factory.backend.asr.config import load_asr_config
from factory.backend.asr.types import DetectedLanguage
from factory.backend.pipeline import transcribe as ts
from factory.backend.selection.transcript_view import expected_transcript_key

PROFILE = "CPU_SMALL_INT8"


def selection_key(env, run_id, language):
    settings, engine, _ = env
    asr = load_asr_config(settings.configs_dir / "asr.toml")
    profile = asr.profile(PROFILE)
    pin = asr.models[profile.model]
    return expected_transcript_key(source_sha256=source_of(engine, run_id)["sha256"], language=language,
                                   model_repo=pin.repo, model_revision=pin.revision, compute_type=profile.compute_type,
                                   asr_identity=asr.identity())


def test_the_expected_key_equals_the_key_of_a_transcript_the_stage_published(transcribe_env):
    _settings, engine, _ = transcribe_env
    run_id, ctx, _audio = staged(transcribe_env)
    ts.run_stage(ctx, deps(speaking()))
    (row,) = transcripts(engine, run_id)
    assert row["state"] == "COMPLETE"
    assert row["producer_key"] == selection_key(transcribe_env, run_id, None)         # the run asked for no language
    assert row["producer_key"] != selection_key(transcribe_env, run_id, "ru")


def test_the_expected_key_follows_the_language_the_run_asked_for(transcribe_env):
    _settings, engine, _ = transcribe_env
    run_id, ctx, _audio = staged(transcribe_env, {**CPU_SNAPSHOT, "language": "RU"})
    engine_stub = speaking(language=DetectedLanguage("ru", 1.0, "CONFIGURED"))
    ts.run_stage(ctx, deps(engine_stub))
    (row,) = transcripts(engine, run_id)
    assert row["producer"]["language_requested"] == "ru"
    assert row["producer_key"] == selection_key(transcribe_env, run_id, "ru")
    assert row["producer_key"] != selection_key(transcribe_env, run_id, None)
