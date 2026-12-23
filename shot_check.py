"""Verify approved shot layers and plan revisions from a CSV ledger, offline."""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

__version__ = "1.0.0"
REQUIRED = {
    "shot", "first", "end", "layer", "state", "approved", "candidate",
    "priority", "fix", "test", "failed_tests",
}


class LedgerError(ValueError):
    """A project rule failed. The message should identify the offending row."""


def require(condition, message):
    if not condition:
        raise LedgerError(message)


def project_path(root, name):
    path = Path(name)
    require(not path.is_absolute() and not path.drive and ".." not in path.parts,
            f"expected a project-relative path, got {name!r}")
    resolved = (root / path).resolve()
    require(resolved != root and resolved.is_relative_to(root),
            f"path outside project or points to root: {name!r}")
    return resolved


def read_ledger(ledger):
    with ledger.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        missing = REQUIRED.difference(headers)
        require(not missing, "missing columns: " + ", ".join(sorted(missing)))
        require(len(headers) == len(set(headers)) and all(headers),
                "empty or repeated column name")
        for row in reader:
            line = reader.line_num
            require(None not in row and None not in row.values(),
                    f"line {line}: wrong number of fields, quote text containing commas")
            yield line, {key: value.strip() for key, value in row.items()}


def next_action(existing, attempts, priority):
    if existing:
        return "REVIEW EXISTING"
    if attempts >= 2:
        return "DIAGNOSE FIRST"
    if priority == "P3":
        return "DEFER"
    return "TEST"


def file_id(path):
    info = path.stat()
    require(path.is_file() and info.st_size > 0, f"expected a nonempty file: {path.name}")
    return info.st_dev, info.st_ino


def inspect_project(ledger, baseline):
    root = ledger.resolve().parent
    reserved = {ledger.resolve(), baseline.resolve()}
    reserved_ids = {file_id(p) for p in reserved if p.is_file()}
    approvals, cuts, digests = {}, {}, {}
    seen, targets, target_ids = set(), set(), set()
    target_parents = set(baseline.resolve().parents)
    tasks = []
    for line, row in read_ledger(ledger):
        shot, layer, state = row["shot"], row["layer"], row["state"]
        key = f"{shot}/{layer}"
        try:
            require(shot and layer and "/" not in shot + layer and key not in seen,
                    "blank, ambiguous or repeated shot/layer")
            seen.add(key)
            first, end = int(row["first"]), int(row["end"])
            require(0 <= first < end, "expected 0 <= first < end")
            require(cuts.setdefault(shot, (first, end)) == (first, end),
                    "layers of a shot must use identical frames")
            require(state in {"keep", "patch", "new"}, "unknown state")
            require(bool(row["approved"]) == (state != "new"),
                    "keep/patch need an approved file, new must have none")
            if state != "new":
                source = project_path(root, row["approved"])
                identity = file_id(source)
                require(identity not in reserved_ids, "ledger or baseline used as media")
                if identity not in digests:
                    with source.open("rb") as media:
                        digests[identity] = hashlib.file_digest(media, "sha256").hexdigest()
                # Preserve the original Shinwari Studio V13.4 snapshot format.
                approvals[key] = [first, end, row["approved"], digests[identity]]
            if state == "keep":
                require(not row["candidate"], "keep cannot have a candidate")
                continue
            priority = row["priority"]
            require(priority in {"P0", "P1", "P2", "P3"}, "expected priority P0 to P3")
            require(row["candidate"] and row["fix"] and row["test"],
                    "supply candidate, fix and test")
            attempts = int(row["failed_tests"] or 0)
            require(attempts >= 0, "failed_tests cannot be negative")
            dest = project_path(root, row["candidate"])
            require(dest not in reserved and dest not in targets,
                    "candidate duplicates a target, ledger or baseline")
            require(dest not in target_parents and not any(
                        parent in targets or parent in reserved for parent in dest.parents),
                    "one candidate would be a directory for another")
            targets.add(dest)
            target_parents.update(dest.parents)
            existing = dest.exists()
            if existing:
                identity = file_id(dest)
                require(identity not in target_ids and identity not in reserved_ids,
                        "candidate aliases another target, ledger or baseline")
                target_ids.add(identity)
            else:
                require(not any(p.exists() and not p.is_dir() for p in dest.parents),
                        "candidate parent must be a directory")
            tasks.append(dict(priority=priority, first=first, end=end, key=key,
                              action=next_action(existing, attempts, priority),
                              candidate=row["candidate"], fix=row["fix"], test=row["test"]))
        except (ValueError, OSError, RuntimeError) as exc:
            raise LedgerError(f"line {line} ({key}): {exc}") from exc

    require(cuts, "no shot rows")
    require(not target_ids.intersection(digests), "candidate conflicts with approved media")
    cursor = 0
    for shot, (first, end) in sorted(cuts.items(), key=lambda item: item[1]):
        require(first == cursor, f"gap or overlap at {shot}: expected frame {cursor}, got {first}")
        require(f"{shot}/picture" in seen, f"{shot}: missing picture layer")
        cursor = end
    tasks.sort(key=lambda task: (task["priority"], task["first"], task["key"]))
    return approvals, cursor, tasks


def verify(original, current):
    require(isinstance(original, dict), "expected a JSON object for the baseline")
    problems = []
    for key in sorted(original.keys() | current.keys()):
        if key not in current:
            problems.append(f"{key}: approval removed")
        elif key not in original:
            problems.append(f"{key}: new approval")
        elif current[key] != original[key]:
            old, new = original[key], current[key]
            require(isinstance(old, list) and len(old) == 4, f"{key}: malformed baseline")
            changes = [label for label, a, b in zip(("first", "end", "path", "content"), old, new)
                       if a != b]
            problems.append(f"{key}: changed " + ", ".join(changes))
    require(not problems, "approval mismatch: " + " | ".join(problems))


def run(args):
    approvals, frames, tasks = inspect_project(args.ledger, args.baseline)
    if args.mode == "snapshot":
        data = json.dumps(approvals, indent=2, sort_keys=True) + "\n"
        with args.baseline.open("x", encoding="utf-8") as stream:
            stream.write(data)
        print(f"Recorded {len(approvals)} approved layers. Save this snapshot with your backup.")
        return
    verify(json.loads(args.baseline.read_text(encoding="utf-8")), approvals)
    if args.json:
        print(json.dumps(dict(approved_layers=len(approvals), frames=frames, tasks=tasks),
                         ensure_ascii=False, indent=2))
        return
    print(f"{len(approvals)} approved layers verified | {frames} frames | {len(tasks)} open items")
    for task in tasks:
        print("{priority} {key} [{first},{end}) {action} -> {candidate} | {fix} | Pass: {test}"
              .format(**task))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=__version__)
    cli.add_argument("mode", choices=("snapshot", "plan"))
    cli.add_argument("ledger", type=Path, help="project CSV, with paths relative to its folder")
    cli.add_argument("baseline", type=Path, help="versioned JSON approval snapshot")
    cli.add_argument("--json", action="store_true", help="print a machine-readable plan")
    args = cli.parse_args(argv)
    if args.json and args.mode != "plan":
        cli.error("--json applies only to plan")
    try:
        run(args)
    except (OSError, ValueError, RuntimeError, csv.Error) as exc:
        print(f"STOP - {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
