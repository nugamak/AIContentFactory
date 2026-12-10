"""Verify the frozen portfolio tables and report the scope of current component evidence."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re


def keyed_rows(path, key):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    result = {row[key]: row for row in rows}
    if "" in result or len(result) != len(rows):
        raise ValueError(f"Empty or repeated {key} in {path.name}")
    return result


def git_id(value):
    return re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value) is not None


def check(inventory, snapshot):
    public = {key: row for key, row in inventory.items() if key.startswith("gh:")}
    if public.keys() != snapshot.keys():
        raise ValueError("The snapshot and inventory contain different repository keys")
    identities = [row["github_id"] for row in public.values()]
    if len(set(identities)) != len(identities) or not all(value.isdecimal() for value in identities):
        raise ValueError("GitHub repository IDs must be unique numeric identifiers")
    levels = Counter()
    historical_files = Counter()
    ranks = []
    for key, repo in public.items():
        row = snapshot[key]
        if "priority_rank" in repo:
            for field in ("product_baseline", "user_value_and_gap", "reuse_path", "hardware_and_integration_cost",
                          "quality_evidence", "commercial_screen"):
                if not repo[field].strip():
                    raise ValueError(f"{key} lacks a product comparison for {field}")
            if repo["priority_rank"]:
                ranks.append(int(repo["priority_rank"]))
        for field in ("github_id", "canonical_url"):
            if repo[field] != row[field]:
                raise ValueError(f"{key} has different {field} values")
        if not git_id(row["head_sha"]) or not git_id(row["entry_document_blob"]):
            raise ValueError(f"{key} has an invalid commit or document digest")
        paths = row["root_license_paths"].split(" | ") if row["root_license_paths"] else []
        blobs = row["root_license_blob_ids"].split(" | ") if row["root_license_blob_ids"] else []
        if len(paths) != len(blobs) or not all(git_id(blob) for blob in blobs):
            raise ValueError(f"{key} has an incomplete license-file reference")
        status = row["historical_file_check"]
        old = row["historical_file_blob"]
        current = row["snapshot_blob_at_historical_path"]
        if status == "NO_PINNED_FILE_IN_EVIDENCE":
            valid = not any((old, current, row["historical_commit_sha"], row["historical_file_path"]))
        else:
            valid = git_id(old) and git_id(row["historical_commit_sha"]) and bool(row["historical_file_path"])
            if status == "PATH_ABSENT_AT_HEAD":
                valid = valid and not current
            else:
                expected = "IDENTICAL_BLOB" if current == old else "DIFFERENT_BLOB"
                valid = valid and git_id(current) and status == expected
        if not valid:
            raise ValueError(f"{key} has inconsistent historical file evidence")
        historical_files[status] += 1
        method = set(filter(None, repo["current_method"].split(" | ")))
        if "RUNTIME_VERIFIED" in method:
            levels["runtime"] += 1
        elif "SOURCE_REVIEWED" in method:
            levels["source_without_runtime_designation"] += 1
        elif method == {"DOCS_ONLY"}:
            levels["documentation_only"] += 1
        elif not method:
            levels["inherited_with_refreshed_metadata"] += 1
        else:
            raise ValueError(f"{key} has an unrecognized evidence method: {method}")
    crosswalk = {part for row in inventory.values() for part in row["origins"].split(" | ")
                 if re.fullmatch(r"(?:SRC|ADD)-\d{3}", part)}
    if sorted(ranks) != list(range(1, len(ranks) + 1)):
        raise ValueError("Priority ranks must be unique and consecutive")
    return {
        "normalized_records": len(inventory),
        "public_repositories": len(public),
        "historical_crosswalk_ids": len(crosswalk),
        "unresolved_historical_records": sum(row["identity"] == "UNRESOLVED" for row in inventory.values()),
        "current_evidence": dict(sorted(levels.items())),
        "historical_file_checks": dict(sorted(historical_files.items())),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("snapshot", type=Path, nargs="+")
    args = parser.parse_args()
    snapshot = {}
    for path in args.snapshot:
        rows = keyed_rows(path, "inventory_key")
        repeated = snapshot.keys() & rows.keys()
        if repeated:
            parser.error(f"repositories repeated across snapshots: {', '.join(sorted(repeated))}")
        snapshot.update(rows)
    print(json.dumps(check(keyed_rows(args.inventory, "key"), snapshot), indent=2))
