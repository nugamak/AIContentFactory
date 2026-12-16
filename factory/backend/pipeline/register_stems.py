"""Local operator command. Only run with a producer digest obtained independently of the delivery."""

from __future__ import annotations

import argparse
import io
import os
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile

from factory.backend.avatar.speech_paths import local_speech_file
from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.pipeline.stem_origin import MAX_BYTES, ROLES, Approval, Bundle, _read, require
from factory.backend.pipeline.storage import MediaPaths, check_ulid


def _consume(data: bytes, residual, *, video: bool) -> None:
    import av
    import numpy as np

    # Decode exactly the bytes whose hashes matched. No secondary file references.
    options = {"enable_drefs": "0", "use_absolute_path": "0"} if video else {}
    with av.open(io.BytesIO(data), format="mov" if video else "flac", options=options) as media:
        require(len(media.streams.audio) == 1 and len(media.streams.video) == int(video)
                and len(media.streams) == 1 + int(video), "ambiguous streams")
        audio = media.streams.audio[0]
        codec = audio.codec_context
        require(audio.index == int(video) and codec.name == "flac" and codec.sample_rate == 48000
                and codec.layout.name == "stereo", "audio format")
        require(audio.start_time == 0 and audio.duration == len(residual)
                and audio.time_base == Fraction(1, 48000), "stream clock")
        if video:
            require(media.streams.video[0].start_time == 0, "source origin")
        offset = 0
        for frame in media.decode(audio):
            end = offset + frame.samples
            require(frame.pts == offset and frame.time_base == audio.time_base and frame.sample_rate == 48000
                    and frame.layout.name == "stereo" and frame.format.name == "s32"
                    and 0 < frame.samples <= 65536 and end <= len(residual), "frame clock or format")
            pcm = frame.to_ndarray().reshape(frame.samples, 2)
            require(not np.any(pcm & 255), "unsupported precision")
            if video:
                residual[offset:end] = pcm >> 8
            else:
                residual[offset:end] -= pcm >> 8
            offset = end
        require(offset == len(residual), "incomplete audio")


def register(media_dir: Path, account: str, source: Path, manifest_sha256: str) -> Approval:
    """Optional ASR environment only. The server never executes this command on upload."""
    check_ulid(account)
    require(local_speech_file(source) and 0 < source.stat().st_size <= MAX_BYTES, "local source or size")
    sha = sha256_file(source)
    # Check the lexical paths before MediaPaths resolves the media root, including mapped drives.
    require(local_speech_file(media_dir / account / "stems" / sha / "origin.json"), "local delivery required")
    paths = MediaPaths(media_dir)
    require(paths.root == media_dir, "redirected media root")
    bundle = Bundle(paths, account, sha)
    doc = bundle.delivery(manifest_sha256)

    import numpy as np

    residual = np.empty((doc.samples, 2), dtype=np.int32)
    _consume(_read(source, MAX_BYTES, bundle.sha), residual, video=True)
    for role in ROLES:
        _consume(bundle.track(doc, role), residual, video=False)
    # Three independently rounded stems and their rounded sum can differ by two 24-bit units.
    worst = max(abs(int(residual.min())), abs(int(residual.max())))
    require(worst <= 2, "non-additive mix")
    approval = Approval(verifier="factory.stems/1", account_id=account, source_sha256=bundle.sha,
                        manifest_sha256=manifest_sha256, max_error_lsb24=worst)
    dst = bundle.approval
    dst.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=dst.parent, delete=False)
    tmp = Path(temp.name)
    try:
        with temp as f:
            f.write(approval.model_dump_json().encode())
            f.flush()
            os.fsync(f.fileno())
        move_no_overwrite(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return approval


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True, help="Independent producer pin for exact origin.json bytes")
    args = parser.parse_args()
    try:
        approved = register(args.data_dir / "media", args.account_id, args.source, args.manifest_sha256)
    except (OSError, ValueError, ImportError, RecursionError) as exc:
        parser.exit(1, f"Registration failed ({type(exc).__name__}): {exc}\n")
    print(approved.model_dump_json())


if __name__ == "__main__":
    main()
