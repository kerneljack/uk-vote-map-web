"""Look up the exact versions we depend on in the public OSV advisory database.

Pure logic with the network injected, so it is testable. The command line is scripts/osv_check.py.
A lookup that fails is an ERROR, never a silent pass: "could not check" must not look like "no advisories".
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9.!+_-]*)(\s|\\|;|$)")
_VENDOR_FOLDER = re.compile(r"^(?P<name>.+)-(?P<version>\d+\.\d+\.\d+)$")


def parse_pins(text):
    """[(name, version)] from a requirements file. Every requirement must be pinned with == to an exact version."""
    pins = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("--"):     # comments, blanks, continued --hash lines
            continue
        match = _PIN.match(line)
        if not match:
            raise ValueError(f"not pinned with == to an exact version, so it cannot be checked exactly: {line!r}")
        pins.append((match.group(1).lower(), match.group(2)))
    if not pins:
        raise ValueError("no pinned requirements found: refusing to report an empty check as clean")
    return pins


def vendored_packages(directory):
    """[(name, version)] for folders named like maplibre-gl-6.15.0 inside the vendor directory."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    found = []
    for entry in directory.iterdir():
        match = _VENDOR_FOLDER.match(entry.name)
        if entry.is_dir() and match:
            found.append((match.group("name"), match.group("version")))
    return sorted(found)


def queries(pins, vendored):
    return ([{"package": {"name": name, "ecosystem": "PyPI"}, "version": version} for name, version in pins]
            + [{"package": {"name": name, "ecosystem": "npm"}, "version": version} for name, version in vendored])


@dataclass
class Result:
    findings: list = field(default_factory=list)    # (name, version, advisory id, summary)
    errors: list = field(default_factory=list)      # lookups that failed or came back garbled
    checked: int = 0

    @property
    def status(self):
        """0 clean, 1 advisories found, 2 the check was incomplete (this wins: an incomplete check proves nothing)."""
        return 2 if self.errors else 1 if self.findings else 0


def run(root, fetch):
    """(status, report text) for a project folder: its pinned requirements.txt plus site/vendor/<name>-<version> folders."""
    root = Path(root)
    try:
        pins = parse_pins((root / "requirements.txt").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return 2, f"INCOMPLETE: could not read the pinned requirements, so nothing was checked: {error}"
    asked = queries(pins, vendored_packages(root / "site" / "vendor"))
    result = check(asked, fetch)
    lines = [f"Looked up {result.checked} of {len(asked)} dependencies in the OSV advisory database."]
    lines += [f"  ADVISORY  {name} {version}: {advisory} {summary}".rstrip() for name, version, advisory, summary in result.findings]
    lines += [f"  ERROR     {error}" for error in result.errors]
    if result.errors:
        lines.append("INCOMPLETE: some lookups failed, so this says nothing about those packages. Do not treat it as clean.")
    elif result.findings:
        lines.append(f"{len(result.findings)} advisories found: read each one and decide whether it applies.")
    else:
        lines.append("Result: no known advisories for any of them.")
    return result.status, "\n".join(lines)


def check(query_list, fetch):
    result = Result()
    for body in query_list:
        name, version = body["package"]["name"], body["version"]
        try:
            response = fetch(body)
        except Exception as error:                       # any failure to ask is an error, whatever its type
            result.errors.append(f"{name} {version}: could not check ({error})")
            continue
        vulns = response.get("vulns", []) if isinstance(response, dict) else None
        if not isinstance(vulns, list) or not all(isinstance(v, dict) and isinstance(v.get("id"), str) for v in vulns):
            result.errors.append(f"{name} {version}: unreadable answer from the advisory database")
            continue
        result.checked += 1
        result.findings += [(name, version, v["id"], v.get("summary", "")) for v in vulns]
    return result
