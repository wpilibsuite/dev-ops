#!/usr/bin/env python3
"""Seed the *local* (miniflare) R2 bucket with a fake tree for development and tests.

File contents are deterministic (derived from the key), so tests can recompute the
expected bytes with `content_for(key, size)`.

    python3 scripts/seed.py                      # seeds .wrangler/state (used by `npm run dev`)
    python3 scripts/seed.py --persist-to DIR     # seeds an isolated state dir (used by tests)
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKET = "packages-bucket"
WRANGLER = str(ROOT / "node_modules" / ".bin" / "wrangler")


@dataclass(frozen=True)
class Fixture:
    key: str
    size: int
    content_type: str | None = None


ISO = "application/vnd.efi.iso"

FIXTURES: list[Fixture] = [
    # Mirrors the production layout.
    Fixture("installer/v2026.2.1/Win64/WPILib_Windows-2026.2.1.iso", 2_500_000, ISO),
    Fixture("installer/v2026.2.1/Linux/WPILib_Linux-2026.2.1.tar.gz", 1_200_000, "application/gzip"),
    Fixture("installer/v2026.2.1/macOSArm/WPILib_macOS-Arm64-2026.2.1.dmg", 900_000, "application/x-apple-diskimage"),
    Fixture("installer/v2027.0.0-alpha-8/Win64/WPILib_Windows-2027.0.0-alpha-8.iso", 3_000_000, ISO),
    Fixture("game-tools/ni-frc-2024-game-tools_24.0.0_offline.iso", 1_300_000, ISO),
    Fixture("game-tools/readme with spaces.txt", 512, "text/plain"),
    # Edge cases.
    Fixture("misc/sizes/999-bytes.bin", 999, "application/octet-stream"),
    Fixture("misc/sizes/1000-bytes.bin", 1000, "application/octet-stream"),
    Fixture("misc/sizes/1234567-bytes.bin", 1_234_567, "application/octet-stream"),
    Fixture("misc/empty.bin", 0, "application/octet-stream"),
    Fixture("misc/no-content-type", 64),
    Fixture("misc/<b>&\"quote'.txt", 10, "text/plain"),
    Fixture("misc/ünïcödé file.txt", 10, "text/plain"),
    Fixture("misc/100%.txt", 10, "text/plain"),
    Fixture("misc/marker/", 0),  # "folder marker" object some S3 tools create; must not be listed
    Fixture("misc/marker/inside.txt", 10, "text/plain"),
]

# More than one R2 list() page (1000 keys) to exercise cursor pagination.
PAGINATION_DIR = "many/"
PAGINATION_COUNT = 1005
FIXTURES += [Fixture(f"{PAGINATION_DIR}file-{i:04d}.txt", 8, "text/plain") for i in range(PAGINATION_COUNT)]


def content_for(key: str, size: int) -> bytes:
    return random.Random(key).randbytes(size)


def fixture(key: str) -> Fixture:
    return next(f for f in FIXTURES if f.key == key)


def seed(persist_to: str | None = None, quiet: bool = False) -> None:
    by_type: dict[str | None, list[Fixture]] = {}
    for f in FIXTURES:
        by_type.setdefault(f.content_type, []).append(f)

    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        for i, (ctype, group) in enumerate(by_type.items()):
            entries = []
            for j, f in enumerate(group):
                path = tmpdir / f"{i}-{j}"
                path.write_bytes(content_for(f.key, f.size))
                entries.append({"key": f.key, "file": str(path)})
            manifest = tmpdir / f"manifest-{i}.json"
            manifest.write_text(json.dumps(entries))

            cmd = [WRANGLER, "r2", "bulk", "put", BUCKET, "--local", "--filename", str(manifest)]
            if ctype:
                cmd += ["--content-type", ctype]
            if persist_to:
                cmd += ["--persist-to", persist_to]
            subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True)
            if not quiet:
                print(f"  {len(group):5d} object(s) as {ctype or '(no content type)'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--persist-to", help="wrangler local state directory (default: .wrangler/state)")
    args = parser.parse_args()
    print(f"Seeding local R2 bucket {BUCKET} with {len(FIXTURES)} objects...")
    try:
        seed(args.persist_to)
    except subprocess.CalledProcessError as e:
        sys.exit(f"wrangler failed:\n{e.stdout}\n{e.stderr}")
    print("Done.")


if __name__ == "__main__":
    main()
