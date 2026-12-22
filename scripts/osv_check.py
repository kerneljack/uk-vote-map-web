#!/usr/bin/env python3
"""Look up every pinned Python dependency and every vendored JavaScript library in the OSV advisory database.

Run: python3 -I scripts/osv_check.py        (standard library only: nothing to install)
Exit code: 0 no known advisories, 1 advisories found, 2 the check was incomplete (e.g. no network).
Only package names and versions are sent (https://api.osv.dev/v1/query); nothing else leaves the machine.
The logic and its tests are in src/votemap/advisories.py.
"""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from votemap.advisories import run  # noqa: E402

OSV_QUERY_URL = "https://api.osv.dev/v1/query"


def fetch(body):
    request = urllib.request.Request(OSV_QUERY_URL, data=json.dumps(body).encode("utf-8"),
                                     headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


if __name__ == "__main__":
    status, report = run(ROOT, fetch)
    print(report)
    sys.exit(status)
