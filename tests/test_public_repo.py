"""Checks that keep the public repository honest.

1. The documentation points at real things: every relative Markdown link (and its #anchor) resolves, and every repository path
   written in backticks exists (paths under data/ and site/data/ are created by the build or by the reader, never committed).
2. Nothing personal is tracked: a maintainer's own domains, hostnames, usernames and addresses must never be committed. The values
   are NOT in this repository: they come from a private list kept outside it, named by the PUBLISH_DENYLIST environment
   variable: one pattern per line, # for comments: literal text where * is any run of hostname/address characters and ? is one
   of them (backslashes ignored), or a regular expression after "re:". A match inside a placeholder name (one with an `example`
   label, e.g. host.example.org) does not count. Without the variable the check is skipped, not passed. Home-directory paths
   and real-looking Land Registry transaction ids are always checked.

Both need git and the documents, which the image build does not have, so this file runs only in a git checkout.
Run: PYTHONPATH=src python3 -m unittest tests.test_public_repo
"""
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IN_CHECKOUT = (ROOT / ".git").exists()
DENYLIST = Path(os.environ["PUBLISH_DENYLIST"]) if os.environ.get("PUBLISH_DENYLIST") else None


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout.decode()
    return [f for f in out.split("\0") if f and (ROOT / f).exists()]


def prose(text):
    """Text outside fenced code blocks (examples there may name files the reader creates)."""
    return re.sub(r"```.*?```", "", text, flags=re.S)


def slug(heading):
    """GitHub's anchor for a heading: lowercase, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    return re.sub(r"[^\w -]", "", text).replace(" ", "-")


def anchors_of(path):
    return {slug(m) for m in re.findall(r"^#{1,6} (.+)$", prose(path.read_text(encoding="utf-8")), flags=re.M)}


CREATED = ("data/", "site/data/", ".venv", ".env")  # made by following the instructions or by the build, never committed
PATH_IN_BACKTICKS = re.compile(
    r"`((?:src|tests|scripts|deploy|docs|site|data)/[^`\s<>*]*|[\w.-]+\.(?:md|py|sh|mjs|json|yml|yaml|conf|txt))`")


def broken_links(docs):
    broken = []
    for doc in docs:
        for target in re.findall(r"\]\(([^)\s]+)\)", prose((ROOT / doc).read_text(encoding="utf-8"))):
            if re.match(r"(https?:|mailto:)", target):
                continue
            path, _, anchor = target.partition("#")
            file = (ROOT / doc) if path == "" else (ROOT / doc).parent / path
            if not file.exists():
                broken.append(f"{doc}: {target} (no such file)")
            elif anchor and file.suffix == ".md" and anchor not in anchors_of(file):
                broken.append(f"{doc}: {target} (no such heading)")
    return broken


def missing_paths(docs, files):
    missing = []
    for doc in docs:
        for raw in PATH_IN_BACKTICKS.findall(prose((ROOT / doc).read_text(encoding="utf-8"))):
            path = re.sub(r"[/:,.]+$", "", raw)
            if "..." in path or (path + "/").startswith(CREATED) or path in CREATED:
                continue
            if not (ROOT / path).exists() and not any(f.endswith("/" + path) for f in files):
                missing.append(f"{doc}: {raw}")
    return missing


WILD = "[A-Za-z0-9_.:-]"


def pattern_of(line):
    """One line of the private list -> a pattern."""
    if line.startswith("re:"):
        return re.compile(line[3:], re.I)
    text = line.replace("\\", "")
    return re.compile("".join(f"{WILD}*" if ch == "*" else WILD if ch == "?" else re.escape(ch) for ch in text), re.I)


def is_placeholder(text, start, end):
    """A match inside a documentation placeholder name (an `example` label) is not the owner's detail."""
    while start > 0 and re.match(WILD, text[start - 1]):
        start -= 1
    while end < len(text) and re.match(WILD, text[end]):
        end += 1
    return bool(re.search(r"(^|\.)example(\.|$)", text[start:end].strip(".:-"), re.I))


def mask(s):
    return s if len(s) <= 4 else s[:2] + "*" * (len(s) - 3) + s[-1]


def matches(patterns, files):
    """'file:line: masked match' for every match outside placeholders in the tracked text files."""
    out = []
    for f in files:
        data = (ROOT / f).read_bytes()
        if b"\0" in data[:8000]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            for pat in patterns:
                for m in pat.finditer(line):
                    if not is_placeholder(line, m.start(), m.end()):
                        out.append(f"{f}:{n}: {mask(m.group(0))}")
    return out


def read_denylist():
    if DENYLIST is None:
        return []
    if not DENYLIST.exists():
        raise FileNotFoundError(f"PUBLISH_DENYLIST names a file that does not exist: {DENYLIST}")
    lines = [l.strip() for l in DENYLIST.read_text(encoding="utf-8").splitlines()]
    return [pattern_of(l) for l in lines if l and not l.startswith("#")]


@unittest.skipUnless(IN_CHECKOUT, "needs a git checkout (the image build has no .git or documents)")
class DocumentationReferences(unittest.TestCase):
    def setUp(self):
        self.files = tracked()
        self.docs = [f for f in self.files if f.endswith(".md") and not f.startswith("site/vendor/")]

    def test_finds_the_documents(self):
        for doc in ("README.md", "CLAUDE.md", "DATA-SOURCES.md", "ATTRIBUTION.md", "CHANGELOG.md"):
            self.assertIn(doc, self.docs)

    def test_every_relative_link_and_anchor_resolves(self):
        self.assertEqual(broken_links(self.docs), [])

    def test_every_backticked_repository_path_exists(self):
        self.assertEqual(missing_paths(self.docs, self.files), [])

    def test_the_checks_themselves_find_problems(self):
        scratch = ROOT / "tests" / "__scratch_doc_check__.md"
        try:
            scratch.write_text("[a](no-such-file.md) [b](../README.md#no-such-heading) [c](../README.md#layout) "
                               "`scripts/no-such-script.sh` `site/data/meta.json` `data/samples/`\n", encoding="utf-8")
            doc = str(scratch.relative_to(ROOT))
            self.assertEqual(len(broken_links([doc])), 2)
            self.assertEqual(missing_paths([doc], self.files), [f"{doc}: scripts/no-such-script.sh"])
        finally:
            scratch.unlink(missing_ok=True)


@unittest.skipUnless(IN_CHECKOUT, "needs a git checkout (the image build has no .git)")
class NothingPersonalIsTracked(unittest.TestCase):
    def setUp(self):
        self.files = tracked()

    def test_nothing_from_the_owners_private_list(self):
        patterns = read_denylist()
        if not patterns:
            self.skipTest("set PUBLISH_DENYLIST to a private list of patterns to run this check")
        self.assertEqual(matches(patterns, self.files), [])

    def test_no_home_directory_paths(self):
        self.assertEqual(matches([re.compile(r"/(home|Users)/[a-z0-9_.-]+/", re.I)], self.files), [])

    def test_no_real_land_registry_transaction_ids(self):
        # A Price Paid transaction id ({8-4-4-4-12} hex) identifies a real sale. Test data uses made-up ids of zeros.
        tid = re.compile(r"\{(?!00000000-0000-0000-0000-)[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")
        self.assertEqual(matches([tid], self.files), [])

    def test_wildcards_regular_expressions_and_placeholders(self):
        self.assertTrue(pattern_of("*.example.org").search("host.example.org"))
        self.assertTrue(pattern_of("203.0.113.*").search("at 203.0.113.15"))
        self.assertFalse(pattern_of("203.0.113.*").search("203.0.1130.1"))
        self.assertFalse(pattern_of("my\\.host").search("myxhost"))  # backslashes are ignored, the dot stays literal
        self.assertTrue(pattern_of("re:(alpha|beta)-\\d+").search("beta-42"))
        # made-up names under the reserved .invalid domain, so no one's real list can match this test's own text
        line = "https://host.example.vpn.invalid and https://box.realnet.vpn.invalid"
        hits = [m.group(0) for m in pattern_of("*.vpn.invalid").finditer(line) if not is_placeholder(line, m.start(), m.end())]
        self.assertEqual(hits, ["box.realnet.vpn.invalid"])

    def test_a_planted_value_is_found_and_masked(self):
        found = matches([re.compile("Sheffield Central")], ["README.md", "tests/test_public_repo.py"])
        self.assertTrue(found)  # this file names it below, in the check itself
        self.assertNotIn("Sheffield Central", " ".join(found))


@unittest.skipUnless(IN_CHECKOUT, "needs a git checkout (the image build has no .git or documents)")
class LicenceStatements(unittest.TestCase):
    """What the documents say about licences must stay accurate (looked up at the publishers' pages on 2026-12-20; this is not legal
    advice). The data is third-party; the code is MIT; the screenshots are published derived data and need the credits beside them."""

    def read(self, name):
        return " ".join((ROOT / name).read_text(encoding="utf-8").split())

    def test_the_screenshots_carry_the_credits_the_data_licences_ask_for(self):
        readme = self.read("README.md")
        start = readme.index("general-election.png")
        beside_the_screenshots = readme[start:readme.index("It is a static site", start)]

        for credit in ("Open Parliament Licence v3.0", "HM Land Registry data © Crown copyright and database right",
                       "Open Government Licence v3.0", "OS data © Crown copyright and database right",
                       "Royal Mail data © Royal Mail copyright and database right", "Office for National Statistics"):
            self.assertIn(credit, beside_the_screenshots, f"missing next to the screenshots: {credit}")

    def test_the_screenshot_credits_use_the_publishers_full_statements_and_link_the_licences(self):
        readme = self.read("README.md")
        start = readme.index("general-election.png")
        beside = readme[start:readme.index("It is a static site", start)]

        plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", beside)      # the words of the links, without the addresses
        for statement in ("Contains Parliamentary information licensed under the Open Parliament Licence v3.0",
                          "Contains HM Land Registry data © Crown copyright and database right 2021. This data is licensed under "
                          "the Open Government Licence v3.0",
                          "Contains OS data © Crown copyright and database right 2026",
                          "Contains Royal Mail data © Royal Mail copyright and database right 2026",
                          "Source: Office for National Statistics licensed under the Open Government Licence v.3.0"):
            self.assertIn(statement, plain, f"not the full statement: {statement}")
        for url in ("https://www.parliament.uk/site-information/copyright-parliament/open-parliament-licence/",
                    "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"):
            self.assertIn(f"]({url})", beside, f"the licence is not linked next to the screenshots: {url}")

    def test_the_readme_does_not_claim_the_repository_holds_no_data_while_it_publishes_derived_screenshots(self):
        readme = self.read("README.md")

        self.assertNotIn("**The repository holds no data.**", readme)
        self.assertIn("holds no source or generated map data", readme)
        self.assertIn("screenshots", readme[readme.index("holds no source or generated map data"):][:400])

    def test_the_readme_states_the_one_real_restriction_accurately_not_as_personal_use_only(self):
        readme = self.read("README.md")

        self.assertNotIn("licensed for personal and non-commercial use", readme)
        self.assertNotIn("The project was built for personal use", readme)
        bullet = readme[readme.index("Public exposure"):][:900]
        self.assertIn("address fields", bullet)
        self.assertIn("postcode", bullet)
        self.assertIn("personal and/or non-commercial use", bullet)
        self.assertIn("residential property price information", bullet)
        self.assertIn("Royal Mail", bullet)

    def test_the_readme_has_a_data_licences_section_for_strangers(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        match = re.search(r"(?ms)^## Data licences\n(.*?)(?=^## )", readme)

        self.assertIsNotNone(match, "a '## Data licences' section")
        section = " ".join(match.group(1).split())
        for needle in ("MIT", "code only", "download", "footer", "Northern Ireland", "BT", "site/vendor/", "BSD-3-Clause", "ATTRIBUTION.md"):
            self.assertIn(needle, section, needle)

    def test_every_document_says_the_map_covers_great_britain_and_leaves_northern_ireland_out(self):
        readme = self.read("README.md")

        self.assertTrue(readme.startswith("# Great Britain elections and house prices"), "the README's title")
        self.assertIn("A map of Great Britain", readme)
        self.assertIn("Northern Ireland is not mapped", readme)
        self.assertNotIn("112 m", readme, "the Northern Ireland offset only mattered while its shapes were drawn")
        self.assertNotIn("A map of the UK", readme)
        claude = self.read("CLAUDE.md")
        self.assertNotIn('shown with "no price data"', claude)
        self.assertIn("Northern Ireland is not mapped", claude)
        self.assertIn("leaves Northern Ireland's boundaries and results out", self.read("ATTRIBUTION.md"))
        self.assertIn("632", self.read("DATA-SOURCES.md"), "the 650 seats become the 632 Great Britain seats once the 18 are dropped")
        index = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>Great Britain elections and house prices</title>", index)
        self.assertIn("<h1>Great Britain elections and house prices</h1>", index)
        self.assertIn('aria-label="Map of Great Britain.', index)
        self.assertNotIn("Map of the United Kingdom", index)

    def test_the_firewall_section_claims_no_more_than_the_rules_do(self):
        readme = self.read("README.md")
        section = readme[readme.index("### Firewall"):]
        section = section[:section.index("\n## ")] if "\n## " in section else section

        # root: the installer is a script from the checkout that the owner runs with sudo; only the SERVICE avoids the checkout
        self.assertNotIn("root never runs a file from your checkout", section)
        self.assertIn("the service never runs a file from your checkout", section)
        self.assertIn("run with `sudo`", section, "the installer itself comes from the checkout: read it before you run it")
        # the README promises the inbound rule only: no claim about what the container may or may not start
        for outbound_claim in ("cannot start connections", "to other machines", "DNS lookups", "never calls out"):
            self.assertNotIn(outbound_claim, section, outbound_claim)
        self.assertIn("accepted **only from the proxy machine**", section)

    def test_the_readme_shows_three_light_theme_pictures_that_exist(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        pictures = re.findall(r"\(docs/screenshots/([a-z-]+\.png)\)", readme)

        self.assertEqual(sorted(pictures), ["general-election.png", "party-share.png", "price-limit.png"])
        for name in pictures:
            self.assertTrue((ROOT / "docs" / "screenshots" / name).is_file(), name)
        self.assertNotIn("dark theme", readme)
        self.assertFalse((ROOT / "docs" / "screenshots" / "price-limit-dark.png").exists(), "the old dark picture is gone")

    def test_the_documents_name_every_deploy_flag_and_what_each_one_skips(self):
        readme, claude, changelog = self.read("README.md"), self.read("CLAUDE.md"), self.read("CHANGELOG.md")

        for flag in ("--scan-only", "--allow-image-findings", "--no-scan"):
            self.assertIn(flag, readme, flag)
        row = readme[readme.index("Update a running Docker deployment"):][:900]
        self.assertIn("source scan still runs", row, "the narrow flag must not read like a way to skip the source scan")
        self.assertIn("--no-scan` skips both", row)
        self.assertIn("--allow-image-findings", claude)
        self.assertIn("--allow-image-findings", changelog)

    def test_the_documents_point_to_the_script_that_builds_both_images(self):
        readme, claude = self.read("README.md"), self.read("CLAUDE.md")

        self.assertIn("./scripts/build-images.sh", readme)
        self.assertIn("--scan", readme[readme.index("./scripts/build-images.sh"):][:300])
        self.assertIn("scripts/build-images.sh", claude)

    def test_the_licence_file_stays_the_plain_mit_text_so_that_github_recognises_it(self):
        licence = (ROOT / "LICENSE").read_text(encoding="utf-8")

        self.assertTrue(licence.startswith("MIT License"))
        self.assertIn("Permission is hereby granted, free of charge", licence)
        self.assertNotIn("MapLibre", licence, "the vendored library's licence is stated in the README, not by editing LICENSE")

    def test_attribution_says_the_postcode_counts_as_address_data_and_claims_nothing_it_could_not_confirm(self):
        text = self.read("ATTRIBUTION.md")
        section = text[text.index("HM Land Registry (Price Paid Data)"):]
        section = section[:section.index("## ", 5)] if "## " in section[5:] else section

        self.assertIn("Address Data", section)
        self.assertRegex(section, r"postcode counts as Address Data", "the claim itself, not just the two words")
        self.assertIn("residential property price information", section)
        # a sentence about the Data Protection Act attributed to the publisher's page could not be found there on 2026-12-20
        self.assertNotIn("users must not breach the Data Protection Act", section)


if __name__ == "__main__":
    unittest.main()
