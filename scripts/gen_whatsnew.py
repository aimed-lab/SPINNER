#!/usr/bin/env python3
"""Generate src/spinner/web/whatsnew.json from CHANGELOG.md.

CHANGELOG.md is the single source of truth. Each release is a section:

    ## <version> - <YYYY-MM-DD>
    <body markdown...>

This script extracts the most recent MAX_ENTRIES releases into a small JSON the
frontend fetches to show the version/date pill and the "What's new" dialog.

Run it after editing CHANGELOG.md (and commit the result):

    python scripts/gen_whatsnew.py
"""

from __future__ import annotations

import datetime as _dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
OUT = ROOT / "src" / "spinner" / "web" / "whatsnew.json"
MAX_ENTRIES = 12

# "## 1.148 - 2026-12-20"  (also tolerates an en/em dash and flexible spaces)
HEADING = re.compile(r"^##\s+(?P<version>\S+)\s*[-–—]\s*(?P<date>\d{4}-\d{2}-\d{2})\s*$")


def parse(text: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    body: list[str] = []
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            if current is not None:
                current["body"] = "\n".join(body).strip()
                entries.append(current)
            current = {"version": m.group("version"), "date": m.group("date")}
            body = []
        elif current is not None:
            body.append(line)
    if current is not None:
        current["body"] = "\n".join(body).strip()
        entries.append(current)
    return entries


def main() -> int:
    if not CHANGELOG.exists():
        print(f"error: {CHANGELOG} not found", file=sys.stderr)
        return 1
    entries = parse(CHANGELOG.read_text(encoding="utf-8"))
    if not entries:
        print("error: no '## <version> - <date>' sections found in CHANGELOG.md", file=sys.stderr)
        return 1
    latest = entries[0]
    payload = {
        "version": latest["version"],
        "date": latest["date"],
        "generated": _dt.date.today().isoformat(),
        "entries": entries[:MAX_ENTRIES],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: v{payload['version']} ({payload['date']}), {len(payload['entries'])} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
