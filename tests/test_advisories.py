"""The dependency advisory check (OSV): reading our pinned versions and looking each one up.

The network is injected, so these tests never touch the internet.
Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import tempfile
import unittest
from pathlib import Path

from votemap.advisories import check, parse_pins, queries, vendored_packages

REQUIREMENTS = """\
# Build-time dependencies. Installed with:
#   python3 -m pip install --require-hashes --only-binary=:all: -r requirements.txt
# Hashes are for the linux aarch64 / CPython 3.13 wheels.
certifi==2026.10.23 \\
    --hash=sha256:e9b54de76e530bb6cf0ccd036787103acb58fd42ba930ea8bf948ddbaa2f61d1
numpy==2.5.4 \\
    --hash=sha256:1c2e71b04c6cad90026e544501bbe0ab9290fa8a4d845e7e8c0d124fb429c988
PyProj==3.8.0 \\
    --hash=sha256:8e01abceec40fd8326637cc207a4da089a3c3f61e64001cbd86951c746c54085

shapely==2.2.0 --hash=sha256:4ed79beb8d4b6cc7c67780fd381feed25848a5f9b8a2385ac5711eccd115647a
"""


class ReadingThePins(unittest.TestCase):
    def test_every_name_and_version_is_read_and_comments_and_hash_lines_are_ignored(self):
        self.assertEqual(parse_pins(REQUIREMENTS), [
            ("certifi", "2026.10.23"), ("numpy", "2.5.4"), ("pyproj", "3.8.0"), ("shapely", "2.2.0")])

    def test_an_unpinned_requirement_is_an_error_because_it_cannot_be_checked_exactly(self):
        for line in ("pytest>=8\n", "requests\n", "numpy~=2.5\n", "numpy==2.*\n"):
            with self.assertRaises(ValueError, msg=line) as caught:
                parse_pins(line)
            self.assertIn("pinned", str(caught.exception))

    def test_an_empty_file_is_an_error_not_a_clean_bill_of_health(self):
        for text in ("", "# only comments\n\n"):
            with self.assertRaises(ValueError):
                parse_pins(text)


class FindingTheVendoredLibraries(unittest.TestCase):
    def test_the_name_and_version_come_from_the_folder_name_and_other_entries_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            vendor = Path(tmp)
            (vendor / "maplibre-gl-6.15.0").mkdir()
            (vendor / "some-other-lib-1.2.3").mkdir()
            (vendor / "README.md").write_text("not a folder")
            (vendor / "a-file-9.9.9").write_text("a FILE whose name looks like a versioned library")
            (vendor / "no-version").mkdir()

            self.assertEqual(vendored_packages(vendor), [("maplibre-gl", "6.15.0"), ("some-other-lib", "1.2.3")])

    def test_a_missing_vendor_folder_means_no_vendored_libraries(self):
        self.assertEqual(vendored_packages(Path("/nonexistent/vendor-folder")), [])


class BuildingTheQueries(unittest.TestCase):
    def test_python_pins_use_the_pypi_ecosystem_and_vendored_libraries_use_npm(self):
        result = queries([("numpy", "2.5.4")], [("maplibre-gl", "6.15.0")])

        self.assertEqual(result, [
            {"package": {"name": "numpy", "ecosystem": "PyPI"}, "version": "2.5.4"},
            {"package": {"name": "maplibre-gl", "ecosystem": "npm"}, "version": "6.15.0"},
        ])


class LookingThemUp(unittest.TestCase):
    QUERIES = [{"package": {"name": "numpy", "ecosystem": "PyPI"}, "version": "2.5.4"},
               {"package": {"name": "maplibre-gl", "ecosystem": "npm"}, "version": "6.15.0"}]

    def test_clean_packages_give_no_findings_and_no_errors(self):
        result = check(self.QUERIES, fetch=lambda body: {})                # OSV answers {} when there is nothing

        self.assertEqual((result.findings, result.errors), ([], []))
        self.assertEqual(result.checked, 2)

    def test_each_advisory_is_reported_with_its_package_version_id_and_summary(self):
        def fetch(body):
            if body["package"]["name"] == "numpy":
                return {"vulns": [{"id": "GHSA-xxxx", "summary": "numpy bad thing"}, {"id": "PYSEC-1"}]}
            return {}

        result = check(self.QUERIES, fetch=fetch)

        self.assertEqual(result.findings, [
            ("numpy", "2.5.4", "GHSA-xxxx", "numpy bad thing"),
            ("numpy", "2.5.4", "PYSEC-1", ""),                              # a missing summary is just empty
        ])
        self.assertEqual(result.errors, [])

    def test_a_lookup_that_fails_is_an_error_never_a_silent_pass(self):
        def fetch(body):
            if body["package"]["name"] == "maplibre-gl":
                raise OSError("network is down")
            return {}

        result = check(self.QUERIES, fetch=fetch)

        self.assertEqual(result.findings, [])
        self.assertEqual(len(result.errors), 1)
        self.assertIn("maplibre-gl", result.errors[0])
        self.assertIn("network is down", result.errors[0])
        self.assertEqual(result.checked, 1, "only the lookup that actually worked counts as checked")

    def test_any_kind_of_failure_while_asking_is_recorded_not_just_network_errors(self):
        for failure in (ValueError("bad JSON"), RuntimeError("boom"), KeyError("x"), TimeoutError("slow"), OSError("down")):
            def fetch(body, failure=failure):
                raise failure

            result = check(self.QUERIES[:1], fetch=fetch)

            self.assertEqual(len(result.errors), 1, repr(failure))
            self.assertEqual(result.status, 2)

    def test_a_garbled_answer_is_an_error_too(self):
        for garbled in ("not a dict", ["vulns"], {"vulns": "nope"}, {"vulns": [{"summary": "no id"}]}):
            result = check(self.QUERIES[:1], fetch=lambda body, g=garbled: g)
            self.assertEqual(len(result.errors), 1, garbled)
            self.assertEqual(result.checked, 0)

    def test_the_exit_status_is_2_for_errors_1_for_findings_and_0_when_clean(self):
        clean = check(self.QUERIES, fetch=lambda body: {})
        found = check(self.QUERIES, fetch=lambda body: {"vulns": [{"id": "X", "summary": "s"}]})
        broken = check(self.QUERIES, fetch=lambda body: (_ for _ in ()).throw(OSError("down")))
        mixed = check(self.QUERIES, fetch=lambda body: {"vulns": [{"id": "X"}]} if body["package"]["name"] == "numpy"
                      else (_ for _ in ()).throw(OSError("down")))

        self.assertEqual((clean.status, found.status, broken.status), (0, 1, 2))
        self.assertEqual(mixed.status, 2, "an incomplete check is never reported as merely 'findings'")


class RunningItOnAProject(unittest.TestCase):
    def project(self, requirements=REQUIREMENTS, vendored=("maplibre-gl-6.15.0",)):
        root = Path(tempfile.mkdtemp())
        (root / "requirements.txt").write_text(requirements)
        (root / "site" / "vendor").mkdir(parents=True)
        for name in vendored:
            (root / "site" / "vendor" / name).mkdir()
        return root

    def test_it_looks_up_every_pin_and_every_vendored_library_and_says_so(self):
        from votemap.advisories import run

        asked = []
        status, report = run(self.project(), fetch=lambda body: asked.append((body["package"]["ecosystem"], body["package"]["name"],
                                                                                 body["version"])) or {})

        self.assertEqual(status, 0)
        self.assertEqual(asked, [("PyPI", "certifi", "2026.10.23"), ("PyPI", "numpy", "2.5.4"), ("PyPI", "pyproj", "3.8.0"),
                                 ("PyPI", "shapely", "2.2.0"), ("npm", "maplibre-gl", "6.15.0")])
        self.assertIn("5 of 5", report)
        self.assertIn("no known advisories", report)

    def test_advisories_are_listed_by_package_and_make_the_status_1(self):
        from votemap.advisories import run

        status, report = run(self.project(), fetch=lambda body: {"vulns": [{"id": "GHSA-1", "summary": "bad"}]}
                             if body["package"]["name"] == "numpy" else {})

        self.assertEqual(status, 1)
        self.assertIn("numpy 2.5.4", report)
        self.assertIn("GHSA-1", report)
        self.assertIn("bad", report)
        self.assertIn("1 advisories found", report)
        self.assertNotIn("no known advisories", report, "a report with a finding must never also say it is clean")
        self.assertIn("Looked up 5 of 5", report)

    def test_an_incomplete_check_says_so_loudly_and_is_status_2(self):
        from votemap.advisories import run

        def fetch(body):
            raise OSError("no route to host")

        status, report = run(self.project(), fetch=fetch)

        self.assertEqual(status, 2)
        self.assertIn("INCOMPLETE", report)
        self.assertIn("no route to host", report)
        self.assertNotIn("no known advisories", report)
        self.assertIn("Looked up 0 of 5", report, "failed lookups must not be counted as looked up")

    def test_a_missing_or_unpinned_requirements_file_is_status_2_not_a_crash_or_a_pass(self):
        from votemap.advisories import run

        for requirements in (None, "numpy>=2\n", ""):
            root = self.project(requirements or "x==1\n")
            if requirements is None:
                (root / "requirements.txt").unlink()
            else:
                (root / "requirements.txt").write_text(requirements)

            status, report = run(root, fetch=lambda body: {})

            self.assertEqual(status, 2, repr(requirements))
            self.assertIn("INCOMPLETE", report)


if __name__ == "__main__":
    unittest.main()
