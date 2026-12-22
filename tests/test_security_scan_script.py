"""Behavioural tests of the Trivy part of scripts/security-scan.sh, with a FAKE `docker` first on PATH.

The script is copied into a throw-away project folder with stand-ins for the parts that need the network or the real tests (the
vendored-hash test and scripts/osv_check.py), so only its handling of Trivy's exit codes is under test. No Docker or network is used.
Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "security-scan.sh"


def setUpModule():
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("tests scripts that are not inside the image")


FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_DOCKER_LOG"
case "$1" in
  info) exit "${FAKE_INFO_RC:-0}" ;;
  run)  exit "${FAKE_TRIVY_RC:-0}" ;;
esac
exit 0
"""


class SecurityScanScript(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.root = self.dir / "project"
        (self.root / "scripts").mkdir(parents=True)
        (self.root / "tests").mkdir()
        shutil.copy(SCRIPT, self.root / "scripts" / "security-scan.sh")
        (self.root / "tests" / "test_vendor.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n        pass\n")
        (self.root / "scripts" / "osv_check.py").write_text("raise SystemExit(0)\n")
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
        self.log = self.dir / "docker.log"

    def run_script(self, **env):
        environment = {"PATH": f"{self.dir / 'bin'}:/usr/bin:/bin", "FAKE_DOCKER_LOG": str(self.log), "HOME": str(self.dir)}
        environment.update({k: str(v) for k, v in env.items()})
        result = subprocess.run(["bash", str(self.root / "scripts" / "security-scan.sh")], capture_output=True, text=True,
                                env=environment, timeout=120)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def test_a_clean_trivy_run_exits_0(self):
        result, calls = self.run_script()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Trivy: nothing found.", result.stdout)
        self.assertEqual(len([c for c in calls if c.startswith("run ")]), 1)

    def test_trivy_is_run_with_its_own_exit_code_for_findings_from_the_pinned_image(self):
        _, calls = self.run_script()

        run = [c for c in calls if c.startswith("run ")][0]
        self.assertIn("--exit-code 10", run, "findings must not share Trivy's exit 1 for its own errors")
        self.assertIn("aquasec/trivy:0.76.0@sha256:", run)

    def test_findings_exit_1_and_are_named(self):
        result, _ = self.run_script(FAKE_TRIVY_RC=10)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Trivy: FINDINGS above.", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout + result.stderr)

    def test_a_trivy_error_is_incomplete_exit_2_not_findings(self):
        # Trivy exits 1 on its own fatal errors: a cache permission problem, a failed database download
        for rc in (1, 2, 125):
            if self.log.exists():
                self.log.unlink()
            result, _ = self.run_script(FAKE_TRIVY_RC=rc)

            self.assertEqual(result.returncode, 2, f"trivy rc {rc}: {result.stdout}{result.stderr}")
            self.assertIn("could not run", result.stdout + result.stderr, rc)
            self.assertNotIn("FINDINGS above", result.stdout, f"trivy rc {rc} must not read as findings")

    def test_the_local_trivy_fallback_also_keeps_findings_apart_from_errors(self):
        # the path used when Docker is not installed cannot be run here with a fake docker, so its text is checked
        text = SCRIPT.read_text(encoding="utf-8")

        self.assertNotRegex(text, r"--exit-code 1\b", "no Trivy call may still use exit code 1 for findings")
        local = text[text.index("trivy fs"):]
        self.assertIn("--exit-code 10", local[:700])
        self.assertRegex(local, r"case \$rc in 0\) ;; 10\) findings=1 ;; \*\) .*errors=1")

    def test_docker_that_cannot_be_used_is_incomplete_and_trivy_is_not_run(self):
        result, calls = self.run_script(FAKE_INFO_RC=1)

        self.assertEqual(result.returncode, 2)
        self.assertIn("SKIPPED", result.stdout + result.stderr)
        self.assertEqual([c for c in calls if c.startswith("run ")], [])


if __name__ == "__main__":
    unittest.main()
