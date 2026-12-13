import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys
import tempfile

import imageio
import imageio_ffmpeg
import torch


def run(root):
    source = root / "phantom_utils.py"
    spec = importlib.util.spec_from_file_location("phantom_utils", source)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    frame_values = torch.linspace(-1, 1, 8).view(1, 1, 8, 1, 1)
    tensor = frame_values.expand(1, 3, 8, 32, 32).contiguous()
    with tempfile.TemporaryDirectory(prefix="factory-phantom-") as work:
        clip = Path(work) / "Кадры 01.mp4"
        result = upstream.cache_video(tensor, save_file=str(clip), fps=24)
        assert result == str(clip)
        reader = imageio.get_reader(str(clip))
        try:
            meta = reader.get_meta_data()
            count = reader.count_frames()
            colors = [round(float(reader.get_data(index).mean()), 3) for index in (0, 7)]
        finally:
            reader.close()
        assert count == 8 and meta["fps"] == 24 and meta["codec"] == "h264", meta
        assert meta["size"] == (32, 32) and colors[0] <= 1 <= 253 <= colors[1], colors
        size = clip.stat().st_size
    data = {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "platform": platform.platform(), "torch": torch.__version__,
        "ffmpeg": imageio_ffmpeg.get_ffmpeg_version().split(" ")[0],
        "count": count, "size_wh": meta["size"], "codec": meta["codec"], "fps": meta["fps"],
        "mean_first_last_luma": colors, "size_bytes": size, "path_with_cyrillic_and_space": True,
    }
    (root / "phantom-result.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run pinned Phantom cache_video locally on authored CPU tensors.")
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder.resolve())
