"""Behavioural tests of scripts/scan-image.sh using a FAKE `docker` program (first on PATH) that records every call.

No Docker is needed or used. This checks the script's exit codes and the exact commands it would run.
Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "scan-image.sh"

FAKE_DOCKER = r"""#!/usr/bin/env bash
# a fake docker: logs its arguments, and fails where the environment says to
echo "$*" >> "$FAKE_DOCKER_LOG"
case "$1" in
  info)  exit "${FAKE_INFO_RC:-0}" ;;
  image) # docker image inspect <name>
         case " $FAKE_UNBUILT " in *" $3 "*) exit 1 ;; esac; exit 0 ;;
  save)  [ "${FAKE_SAVE_RC:-0}" -ne 0 ] && exit "$FAKE_SAVE_RC"
         while [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && { : > "$2"; echo "$2" >> "$FAKE_DOCKER_LOG.tarballs"; }; shift; done; exit 0 ;;
  run)   exit "${FAKE_TRIVY_RC:-0}" ;;
esac
exit 0
"""


class ScanImageScript(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        fake = self.dir / "bin" / "docker"
        fake.parent.mkdir()
        fake.write_text(FAKE_DOCKER)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.log = self.dir / "docker.log"

    def run_script(self, *args, **env):
        environment = {"PATH": f"{self.dir / 'bin'}:/usr/bin:/bin", "FAKE_DOCKER_LOG": str(self.log), "HOME": str(self.dir),
                       "TMPDIR": str(self.dir)}
        environment.update({k: str(v) for k, v in env.items()})
        result = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=environment, timeout=60)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def test_a_clean_scan_of_both_default_images_exits_0_after_saving_and_scanning_each(self):
        result, calls = self.run_script(IMAGE_TAG="abc123")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("No findings in any image", result.stdout)
        self.assertEqual([c for c in calls if c.startswith("save ")].__len__(), 2)
        saved = " ".join(c for c in calls if c.startswith("save "))
        self.assertIn("uk-vote-map-web:abc123", saved)
        self.assertIn("uk-vote-map-tools:abc123", saved)

    def test_trivy_is_run_from_the_pinned_image_on_a_read_only_tarball_and_never_gets_the_docker_socket(self):
        _, calls = self.run_script()

        runs = [c for c in calls if c.startswith("run ")]
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertIn("aquasec/trivy:0.76.0@sha256:2416d1f74045b57274df1a340eee6b510cacd73c66a6ccb8da092b117eb7d222", run)
            self.assertIn("image --input /work/image.tar", run)
            self.assertIn("--ignore-unfixed", run)
            self.assertIn("--exit-code 10", run, "findings use their own code, so a Trivy error (exit 1) cannot pass for findings")
            self.assertIn(":/work:ro", run)
            self.assertNotIn("docker.sock", run)
            self.assertNotIn("latest", run)

    def test_findings_in_an_image_exit_1_and_are_named(self):
        result, _ = self.run_script(FAKE_TRIVY_RC=10)

        self.assertEqual(result.returncode, 1)
        self.assertIn("FINDINGS", result.stdout)
        self.assertNotIn("No findings in any image", result.stdout)

    def test_a_trivy_error_is_not_mistaken_for_findings(self):
        # Trivy exits 1 on its own fatal errors (a cache permission problem, a database download that failed): that is
        # INCOMPLETE, not "findings", or a crash could be waved through as findings that were judged harmless
        result, _ = self.run_script(FAKE_TRIVY_RC=1)

        self.assertEqual(result.returncode, 2)
        self.assertIn("INCOMPLETE", result.stdout + result.stderr)
        self.assertNotIn("FINDINGS", result.stdout + result.stderr)
        self.assertNotIn("No findings in any image", result.stdout)

    def test_trivy_failing_to_run_is_incomplete_exit_2_never_a_pass(self):
        result, _ = self.run_script(FAKE_TRIVY_RC=125)

        self.assertEqual(result.returncode, 2)
        self.assertIn("INCOMPLETE", result.stdout + result.stderr)
        self.assertNotIn("No findings in any image", result.stdout)

    def test_docker_not_usable_is_incomplete_exit_2_and_nothing_is_saved_or_run(self):
        result, calls = self.run_script(FAKE_INFO_RC=1)

        self.assertEqual(result.returncode, 2)
        self.assertIn("INCOMPLETE", result.stderr)
        self.assertEqual([c for c in calls if c.startswith(("save ", "run "))], [])

    def test_an_image_that_was_never_built_is_incomplete_and_the_other_is_still_scanned(self):
        result, calls = self.run_script(IMAGE_TAG="t", FAKE_UNBUILT="uk-vote-map-tools:t")

        self.assertEqual(result.returncode, 2)
        self.assertIn("INCOMPLETE: this image has not been built", result.stderr)
        self.assertEqual(len([c for c in calls if c.startswith("run ")]), 1, "the built image was still scanned")
        self.assertNotIn("No findings in any image", result.stdout)

    def test_a_failure_to_save_an_image_is_incomplete(self):
        result, calls = self.run_script(FAKE_SAVE_RC=1)

        self.assertEqual(result.returncode, 2)
        self.assertEqual([c for c in calls if c.startswith("run ")], [], "nothing is scanned from a tarball that was not made")

    def test_findings_and_an_unbuilt_image_together_report_both_and_exit_2(self):
        result, _ = self.run_script(IMAGE_TAG="t", FAKE_UNBUILT="uk-vote-map-tools:t", FAKE_TRIVY_RC=10)

        self.assertEqual(result.returncode, 2, "an incomplete scan outranks findings in the exit code")
        self.assertIn("FINDINGS were reported above", result.stdout)
        self.assertIn("INCOMPLETE", result.stdout)

    def test_images_named_on_the_command_line_replace_the_defaults(self):
        result, calls = self.run_script("my-image:1", "other:2")

        self.assertEqual(result.returncode, 0)
        saved = [c for c in calls if c.startswith("save ")]
        self.assertEqual(len(saved), 2)
        self.assertTrue(saved[0].startswith("save my-image:1") and saved[1].startswith("save other:2"))

    def test_the_severity_can_be_changed_and_defaults_to_high_and_critical(self):
        _, default_calls = self.run_script()
        self.log.unlink()
        _, wider_calls = self.run_script(SEVERITY="MEDIUM,HIGH,CRITICAL")

        self.assertIn("--severity HIGH,CRITICAL", [c for c in default_calls if c.startswith("run ")][0])
        self.assertIn("--severity MEDIUM,HIGH,CRITICAL", [c for c in wider_calls if c.startswith("run ")][0])

    def test_the_temporary_tarball_is_gone_afterwards_even_after_a_failure(self):
        for rc in (0, 10, 1, 125):
            tar_log = Path(str(self.log) + ".tarballs")
            if tar_log.exists():
                tar_log.unlink()
            if self.log.exists():
                self.log.unlink()
            self.run_script(FAKE_TRIVY_RC=rc)
            for line in tar_log.read_text().splitlines():
                self.assertFalse(Path(line).exists(), f"{line} was left behind (trivy rc={rc})")
            leftovers = [p.name for p in self.dir.iterdir() if p.name.startswith("tmp.")]
            self.assertEqual(leftovers, [], f"the temporary folder was left behind (trivy rc={rc})")


if __name__ == "__main__":
    unittest.main()
