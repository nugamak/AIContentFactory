"""Exercise the pinned Chatterbox multilingual text frontend with a fresh offline cache."""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path


def check_blob(path, expected):
    data = path.read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the selected upstream blob")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tokenizer", type=Path)
    parser.add_argument("vocab", type=Path)
    parser.add_argument("prompts", type=Path, help="prompts.json written by the voice-listening trial")
    parser.add_argument("--without-pkuseg", action="store_true", help="Simulate an environment without the optional Chinese segmenter")
    args = parser.parse_args()
    check_blob(args.tokenizer, "84d45d35d2db9c6c576a4af98a7ab91a704af9f2")
    check_blob(args.vocab, "d27fb3f2fd38ca39b7bbfbf83a13b3c617e551df")
    attempts = []
    def offline(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            attempts.append(event)
            raise RuntimeError("The tokenization trial requires local files")
    with tempfile.TemporaryDirectory() as cache:
        os.environ.update(HF_HOME=cache, PKUSEG_HOME=str(Path(cache)/"pkuseg"), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
        sys.addaudithook(offline)
        if args.without_pkuseg:
            sys.modules["spacy_pkuseg"] = None
        spec = importlib.util.spec_from_file_location("selected_chatterbox_tokenizer", args.tokenizer)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        local_vocab = Path(cache) / args.vocab.name
        local_vocab.write_bytes(args.vocab.read_bytes())
        tokenizer = module.MTLTokenizer(str(local_vocab))
        vocab = tokenizer.tokenizer.get_vocab()
        result = []
        for pair in json.loads(args.prompts.read_bytes()):
            lang = pair["id"].split("-")[0]
            text = pair["prompt"]
            tokens = tokenizer.text_to_tokens(text, language_id=lang).flatten().tolist()
            if not tokens or tokens[0] != vocab[f"[{lang}]"]:
                raise AssertionError(f"Incorrect language prefix on {pair['id']}")
            result.append({"id": pair["id"], "tokens": len(tokens), "unknown": tokens.count(vocab["[UNK]"]),
                           "stress_marks": tokenizer.decode(tokens).count("\u0301")})
        if attempts:
            raise AssertionError(attempts)
        print(json.dumps({"network_socket_attempts": len(attempts), "pairs": result}, indent=2))


if __name__ == "__main__":
    main()
