import argparse
from hashlib import sha256
import importlib
import json
from pathlib import Path
import platform
import sys
import types


def run(root):
    package = types.ModuleType("python_multipart")
    package.__path__ = [str(root/"python_multipart")]
    sys.modules[package.__name__] = package
    leaf = importlib.import_module("python_multipart.multipart")
    text = "Сцена 2".encode("utf-8")
    authored_rgb = bytes(range(96))
    boundary = b"factory-scene-42"
    body = (
        b"--" + boundary + b"\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\n" + text
        + b"\r\n--" + boundary
        + b"\r\nContent-Disposition: form-data; name=\"rgb\"; filename=\"scene.rgb\""
        + b"\r\nContent-Type: application/octet-stream\r\n\r\n" + authored_rgb
        + b"\r\n--" + boundary + b"--\r\n"
    )
    outs = []
    for step in (1,7,32,len(body)):
        contents = []
        parser = leaf.MultipartParser(boundary, callbacks={
            "on_part_begin": lambda: contents.append(bytearray()),
            "on_part_data": lambda data,start,end: contents[-1].extend(data[start:end]),
        })
        written = sum(parser.write(body[i:i+step]) for i in range(0,len(body),step))
        parser.finalize()
        assert written == len(body) and contents == [text,authored_rgb]
        outs.append({"chunk_bytes":step,"body_bytes":written,"parts":[len(p) for p in contents]})
    modules = ["multipart.py","decoders.py","exceptions.py"]
    result = {
        "platform":platform.platform(),"python":platform.python_version(),
        "sha256":{m:sha256((root/"python_multipart"/m).read_bytes()).hexdigest() for m in modules},
        "chunk_trials":outs,"rgb_sha256":sha256(authored_rgb).hexdigest(),
    }
    (root/"multipart-result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run pinned multipart parsing on an authored small upload.")
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder.resolve())
