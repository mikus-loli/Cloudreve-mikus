#!/usr/bin/env python3
"""Build the deterministic assets.zip embedded into the Cloudreve binary.

The upstream Vite build writes a version.json that does not match the
Cloudreve backend version. This script rewrites it, sorts all files, fixes
ZIP timestamps/permissions, and wraps the build under assets/build/ so the
Go embed in application/statics can serve it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
ZIP_UNIX_FILE_MODE = 0o100644 << 16
ZIP_PREFIX = "assets/build/"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path, help="Vite build output directory")
    parser.add_argument("--output", required=True, type=Path, help="Path of the assets.zip to write")
    parser.add_argument("--name", default="cloudreve-frontend", help="Front-end static resource name")
    parser.add_argument("--version", required=True, help="Cloudreve backend version to embed")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    build_dir = args.build_dir.resolve()
    if not build_dir.is_dir():
        raise SystemExit(f"build directory not found: {build_dir}")

    version_file = build_dir / "version.json"
    version_file.write_text(
        json.dumps({"name": args.name, "version": args.version}, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )

    files = sorted(path for path in build_dir.rglob("*") if path.is_file())
    if not files:
        raise SystemExit(f"build directory is empty: {build_dir}")

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            relative = path.relative_to(build_dir).as_posix()
            info = zipfile.ZipInfo(ZIP_PREFIX + relative, date_time=ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix
            info.external_attr = ZIP_UNIX_FILE_MODE
            archive.writestr(info, path.read_bytes())

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"Packaged {len(files)} files into {output} ({output.stat().st_size} bytes, sha256 {digest})")


if __name__ == "__main__":
    main()
