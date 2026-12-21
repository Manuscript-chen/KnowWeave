#!/usr/bin/env python3
"""Extract release notes for a specific version from CHANGELOG.md (Keep a Changelog).

Usage:
  python scripts/extract_changelog.py 0.4.0 --changelog CHANGELOG.md --output release-notes.md
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def extract_version_notes(changelog_text: str, version: str) -> str:
    clean_ver = str(version or "").strip()
    if clean_ver.lower().startswith("v"):
        clean_ver = clean_ver[1:]
    if not clean_ver:
        return ""

    heading_re = re.compile(rf"^##\s+\[?v?{re.escape(clean_ver)}\]?(?:\s|$)", re.IGNORECASE)
    next_heading_re = re.compile(r"^##\s+")

    lines = changelog_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start_idx = -1
    for i, line in enumerate(lines):
        if heading_re.match(line.strip()):
            start_idx = i + 1
            break
    if start_idx < 0:
        return ""

    collected: list[str] = []
    for line in lines[start_idx:]:
        if next_heading_re.match(line.strip()):
            break
        collected.append(line)

    body = "\n".join(collected).strip()
    return body


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract version notes from CHANGELOG.md.")
    ap.add_argument("version", help="Version string (with or without leading v)")
    ap.add_argument("--changelog", default="CHANGELOG.md", help="Path to CHANGELOG.md")
    ap.add_argument("--output", default="", help="Optional output file path")
    args = ap.parse_args()

    src = Path(args.changelog)
    if not src.is_file():
        if args.output:
            Path(args.output).write_text("", encoding="utf-8")
        return 0

    notes = extract_version_notes(src.read_text(encoding="utf-8"), args.version)
    if args.output:
        Path(args.output).write_text(notes + ("\n" if notes else ""), encoding="utf-8")
    else:
        if notes:
            sys.stdout.write(notes + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
