#!/usr/bin/env python3
"""Verify a frozen model's path, size, and SHA-256 without modifying it."""

import argparse
import hashlib
import json
import pathlib
import re
import sys


SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_args():
    parser = argparse.ArgumentParser(
        description="Read and verify a frozen .cmo3 baseline."
    )
    parser.add_argument("--path", required=True, type=pathlib.Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--size", type=int)
    return parser.parse_args()


def main():
    args = parse_args()
    expected_hash = args.sha256.lower()
    if not SHA256_RE.fullmatch(expected_hash):
        raise SystemExit("--sha256 must contain exactly 64 hexadecimal characters")

    try:
        path = args.path.expanduser().resolve(strict=True)
        stat = path.stat()
        actual_hash = hash_file(path)
    except (OSError, RuntimeError) as exc:
        print(
            json.dumps(
                {
                    "result": "ERROR",
                    "path": str(args.path),
                    "error": str(exc),
                },
                indent=2,
            )
        )
        return 2

    hash_matches = actual_hash == expected_hash
    size_matches = args.size is None or stat.st_size == args.size
    passed = path.is_file() and hash_matches and size_matches
    result = {
        "result": "PASS" if passed else "FAIL",
        "path": str(path),
        "isFile": path.is_file(),
        "expectedSha256": expected_hash,
        "actualSha256": actual_hash,
        "sha256Matches": hash_matches,
        "expectedSizeBytes": args.size,
        "actualSizeBytes": stat.st_size,
        "sizeMatches": size_matches,
    }
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
