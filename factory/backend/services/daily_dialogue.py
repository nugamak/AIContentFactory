"""Use the exact fictional character and dialogue saved in a Daily entry."""

from factory.backend.avatar import service as avatar, speech
from factory.backend.creative import reference_cut
from factory.backend.services import social_daily as daily


def directions(conn, settings, slug, packet):
    account, shots, _, _ = reference_cut._context(conn, slug, packet)
    doc = daily._plan(conn, account, packet["plan_id"], packet["plan_version"])["document"]
    actor = doc["character"]
    if not actor or doc.get("second_character"):
        return {}
    profile = actor["payload"].get("avatar_voice")
    if not profile:
        return {}
    available = profile in speech.configured_profiles(settings)
    return {shot["scene_id"]: {"text": raw["dialogue"].strip(), "voice": profile, "available": available,
                              "seconds": shot["end_s"] - shot["start_s"]}
            for shot, raw in zip(shots, doc["plan"]["shots"], strict=True)
            if 1 <= len(raw["dialogue"].strip()) <= 600}


def synthesize(engine, settings, slug, entry, packet_sha, scene):
    packet = daily.production_packet(engine, slug, entry)
    if packet["packet_sha256"] != packet_sha:
        daily.fail("CUT_PACKET_STALE")
    with engine.connect() as conn:
        direction = directions(conn, settings, slug, packet).get(scene)
    if not direction or not direction["available"]:
        daily.fail("DAILY_VOICE_UNAVAILABLE", 422)
    try:
        return speech.synthesize(settings, direction["voice"], direction["text"], direction["seconds"])
    except avatar.AvatarError as exc:
        daily.fail(exc.code, exc.status)
