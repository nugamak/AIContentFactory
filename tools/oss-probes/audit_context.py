"""Prepare local source context or read a cached map of a public upstream."""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from importlib.metadata import version
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest.mock import patch
from urllib.request import Request, urlopen


GITINGEST_VERSION = "0.3.1"
GITDIAGRAM_SOURCE = "c816410644459e38a52a768825d42f61483d9845"
SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
PUBLIC_REPO = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
DROP_DIRECTORIES = {
    ".git", ".agents", ".codex", ".aws", ".cache", ".venv", "venv", "node_modules", "vendor",
    "site-packages", "target", "dist", "build", "data", "media", "assets", "weights",
    "checkpoints", "logs", "secrets", "credentials", "config", "configs", "runtime",
}
SOURCE_SUFFIXES = {".c", ".cpp", ".cs", ".css", ".go", ".h", ".hpp", ".java", ".js", ".jsx", ".md",
                   ".mjs", ".py", ".rs", ".sh", ".sql", ".ts", ".tsx"}
MANIFESTS = {"cargo.toml", "go.mod", "package.json", "pyproject.toml", "requirements.txt",
             "tsconfig.json", "license", "copying", "notice", "makefile"}
SENSITIVE_NAMES = re.compile(r"(^\.env(?:[._-]|$)|(?:credentials?|secrets?)(?:[._-]|$)|^id_(?:rsa|dsa|ecdsa|ed25519)|"
                             r"^\.?(?:npmrc|netrc|pypirc)$)", re.IGNORECASE)
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]{15,})\b"
    r"|(?im:\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|password)\b[\"']?\s*[:=]\s*"
    r"[\"'][A-Za-z0-9_+./=-]{16,}[\"'])"
)
BANNER = re.compile(r"(?m)^[=]{20,}\nFILE: (.+)\n[=]{20,}$")


def git(repo, *args):
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repo), *args], env=env, timeout=30)


def file_decision(name, mode, size, maximum):
    path = PurePosixPath(name)
    if path.is_absolute() or SECRET_TEXT.search(name) or any(
        p in {"", ".", ".."} or PureWindowsPath(p).is_reserved() or p.rstrip(" .") != p
        or re.search(r'[\\:\x00-\x1f<>|?*"]', p) for p in name.split("/")
    ):
        return "unsafe path"
    if mode not in {"100644", "100755"}:
        return "symlink or submodule"
    if any(p.casefold() in DROP_DIRECTORIES for p in path.parts[:-1]) or SENSITIVE_NAMES.search(path.name):
        return "excluded directory or sensitive filename"
    if path.suffix.casefold() not in SOURCE_SUFFIXES and path.name.casefold() not in MANIFESTS:
        return "outside text source and build manifest allowlist"
    if size > maximum:
        return "above file size limit"
    return None


def stage_files(repo, sha, stage, includes, excludes, maximum):
    selected, skipped = [], []
    outside = 0
    for row in git(repo, "ls-tree", "-rlz", "--full-tree", sha).split(b"\0"):
        if not row:
            continue
        info, raw_name = row.split(b"\t", 1)
        name = raw_name.decode("utf-8", errors="surrogateescape")
        if not any(fnmatchcase(name, pattern) for pattern in includes):
            outside += 1
            continue
        mode, _, blob, size = info.decode("ascii").split()
        reason = "operator exclusion" if any(fnmatchcase(name, p) for p in excludes) else file_decision(
            name, mode, 0 if size == "-" else int(size), maximum)
        if not reason:
            content = git(repo, "cat-file", "blob", blob)
            try:
                plain = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                reason = "not UTF-8 text"
            else:
                if "\0" in plain or not plain.strip():
                    reason = "empty or binary content"
                elif SECRET_TEXT.search(plain):
                    reason = "credential-like content"
        if reason:
            skipped.append({"path": "<redacted>" if SECRET_TEXT.search(name) else name, "reason": reason})
            continue
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        selected.append({"path": name, "blob": blob, "bytes": len(content),
                         "sha256": hashlib.sha256(content).hexdigest()})
    if not selected:
        raise ValueError("The reviewed include filters selected no eligible files")
    return selected, skipped, outside


def offline_ingest(stage, selected, maximum):
    from gitingest import output_formatter
    from gitingest.ingestion import ingest_query
    from gitingest.query_parser import parse_local_dir_path

    def deny_external(event, _args):
        if ((event.startswith("socket.") and event != "socket.gethostname")
                or event in {"subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn"}):
            raise RuntimeError("The local Gitingest phase attempted external access")

    # The local query bypasses token resolution and remote clone support. Token estimation
    # may lazily fetch an encoding table, so omit that optional summary field.
    query = parse_local_dir_path(str(stage))
    query.slug = "snapshot"
    query.max_file_size = maximum
    # Cache the OS query before blocking subprocesses. Python 3.11 may run ver on Windows.
    platform.system()
    sys.addaudithook(deny_external)
    with patch.object(output_formatter, "_format_token_count", return_value=None):
        summary, tree, content = ingest_query(query)
    listed = [name.replace("\\", "/") for name in BANNER.findall(content)]
    if sorted(listed) != sorted(entry["path"] for entry in selected):
        raise RuntimeError("Gitingest output did not contain exactly the selected snapshot files")
    return (summary + "\n" + tree + "\n" + content).encode("utf-8")


def save(output, name, data, receipt):
    output.mkdir()
    (output / name).write_bytes(data)
    receipt["sha256"] = hashlib.sha256(data).hexdigest()
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def local_context(args):
    if version("gitingest") != GITINGEST_VERSION or sys.prefix == sys.base_prefix:
        raise ValueError(f"Run from the isolated Gitingest {GITINGEST_VERSION} environment")
    repo = args.checkout.resolve(strict=True)
    if Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel")).strip()).resolve() != repo:
        raise ValueError("Pass the root of the existing local Git checkout")
    sha = git(repo, "rev-parse", "--verify", f"{args.sha}^{{commit}}").decode().strip()
    if sha != args.sha:
        raise ValueError("Pass the full, locally available commit SHA")
    output = args.output.resolve()
    if output.is_relative_to(repo):
        git(repo, "check-ignore", "-q", "--", output.relative_to(repo).as_posix() + "/")
    with tempfile.TemporaryDirectory(prefix="factory-audit-") as directory:
        stage = Path(directory) / "snapshot"
        stage.mkdir()
        selected, skipped, outside = stage_files(repo, sha, stage, args.include, args.exclude, args.max_file_bytes)
        digest = offline_ingest(stage, selected, args.max_file_bytes)
    save(output, "digest.txt", digest, {
        "kind": "local-source-context", "sha": sha, "tool": "gitingest", "tool_version": GITINGEST_VERSION,
        "max_file_bytes": args.max_file_bytes, "include": args.include, "exclude": args.exclude,
        "included": selected, "excluded_within_scope": skipped, "outside_scope": outside,
    })
    print(f"Prepared {len(selected)} files at {sha}")


def public_map(args):
    if not PUBLIC_REPO.fullmatch(args.repository) or args.repository.casefold() == "nugamak/aicontentfactory":
        raise ValueError("Choose a public upstream outside Factory")
    headers = {"User-Agent": "Factory-OSS-Audit", "Accept": "application/vnd.github+json"}
    metadata_url = "https://api.github.com/repos/" + args.repository
    with urlopen(Request(metadata_url, headers=headers), timeout=15) as response:
        metadata = json.load(response)
    if metadata.get("private") is not False or metadata.get("full_name", "").casefold() != args.repository.casefold():
        raise ValueError("GitHub did not identify this exact repository as public")
    source = "https://gitdiagram.com/" + args.repository + ".md"
    headers["Accept"] = "text/markdown"
    with urlopen(Request(source, headers=headers), timeout=20) as response:
        content = response.read(1024 * 1024 + 1)
        if response.headers.get_content_type() != "text/markdown" or len(content) > 1024 * 1024:
            raise ValueError("GitDiagram did not return a bounded public Markdown map")
    markdown = content.decode("utf-8")
    if (f"# {args.repository} architecture".casefold() not in markdown.casefold()
            or not re.search(r"\x60{3}mermaid", markdown)):
        raise ValueError("GitDiagram has no complete diagram for this public repository")
    updated = re.search(r"last updated (\d{4}-\d{2}-\d{2})", markdown)
    save(args.output, "diagram.md", content, {
        "kind": "public-architecture-map", "repository": metadata["full_name"], "url": source,
        "tool": "gitdiagram", "tool_source_pin": GITDIAGRAM_SOURCE, "comparison_source_sha": args.sha,
        "diagram_source_sha": None, "published_date": updated[1] if updated else None,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    print(f"Read the cached map for {args.repository}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("local")
    ingest.add_argument("--checkout", type=Path, required=True)
    ingest.add_argument("--include", action="append", required=True)
    ingest.add_argument("--exclude", action="append", default=[])
    ingest.add_argument("--max-file-bytes", type=int, default=128 * 1024)
    diagram = commands.add_parser("public-map")
    diagram.add_argument("repository")
    for command in (ingest, diagram):
        command.add_argument("--sha", required=True)
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not SHA.fullmatch(args.sha):
        parser.error("--sha needs a full 40- or 64-character Git commit ID")
    if args.command == "local":
        if args.max_file_bytes < 1:
            parser.error("--max-file-bytes must be positive")
        local_context(args)
    else:
        public_map(args)


if __name__ == "__main__":
    main()
