"""Prepare Flutter metadata using Codemagic's project-wide build counter.

No API calls, credentials, dependencies, Git writes, or upload actions.
Install this command in Codemagic's Pre-build step; see README.md.
"""

import argparse
import os
import re
import sys
from pathlib import Path

OFFSET = 1000
VERSION = re.compile(
    r"^(version:[ \t]*)([0-9]+\.[0-9]+\.[0-9]+)\+([0-9]+)([ \t]*(?:#[^\r\n]*)?)\r?$",
    re.MULTILINE,
)


def prepare(path, project_counter, *, overrides=None, dry_run=False):
    if not re.fullmatch(r"[1-9][0-9]*", project_counter or ""):
        raise ValueError(
            "PROJECT_BUILD_NUMBER must be a positive integer; nothing changed."
        )
    text = path.read_bytes().decode("utf-8")
    matches = list(VERSION.finditer(text))
    if len(matches) != 1:
        raise ValueError(
            "Expected exactly one Flutter version: x.y.z+number; nothing changed."
        )
    match = matches[0]
    name = match[2]
    build = OFFSET + int(project_counter)
    if build < int(match[3]):
        raise ValueError(
            "Generated build is below pubspec build; review the offset before proceeding."
        )
    overrides = overrides or {}
    if overrides.get("FLUTTER_BUILD_NUMBER") not in (None, "", str(build)):
        raise ValueError(
            "Remove the fixed FLUTTER_BUILD_NUMBER override; nothing changed."
        )
    if overrides.get("FLUTTER_BUILD_NAME") not in (None, "", name):
        raise ValueError("FLUTTER_BUILD_NAME conflicts with pubspec; nothing changed.")
    prepared = text[: match.start(3)] + str(build) + text[match.end(3) :]
    if not dry_run and prepared != text:
        path.write_bytes(prepared.encode("utf-8"))
    return name, build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pubspec",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "pubspec.yaml",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        name, build = prepare(
            args.pubspec,
            os.environ.get("PROJECT_BUILD_NUMBER"),
            overrides=os.environ,
            dry_run=args.dry_run,
        )
    except (ValueError, OSError, UnicodeError) as error:
        # Do not print environment values or exception details containing secrets.
        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Cannot read/write pubspec metadata."
        )
        print(message, file=sys.stderr)
        return 2
    print(
        f"{'Planned' if args.dry_run else 'Prepared'} iOS version {name}, build {build} (PROJECT_BUILD_NUMBER + {OFFSET})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
