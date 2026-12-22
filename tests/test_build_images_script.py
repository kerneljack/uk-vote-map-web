"""Behavioural tests of scripts/build-images.sh with FAKE `docker` and `uname` programs (first on PATH) that record every call.

No Docker is used. The script is copied into a throw-away project folder with a stand-in scripts/scan-image.sh, so the exact commands
it would run, its exit codes and its messages can be checked. Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build-images.sh"


def setUpModule():
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("tests scripts that are not inside the image")


FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
case "$1" in
  info)  exit "${FAKE_INFO_RC:-0}" ;;
  build) exit "${FAKE_BUILD_RC:-0}" ;;
esac
exit 0
"""
FAKE_UNAME = '#!/usr/bin/env bash\necho "${FAKE_ARCH:-aarch64}"\n'
FAKE_SCAN = '#!/usr/bin/env bash\necho "scripts/scan-image.sh $*" >> "$FAKE_LOG"\nexit "${FAKE_SCAN_RC:-0}"\n'


def write_executable(path, body):
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class BuildImagesScript(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.root = self.dir / "project dir"          # a space in the path on purpose
        (self.root / "scripts").mkdir(parents=True)
        shutil.copy(SCRIPT, self.root / "scripts" / "build-images.sh")
        write_executable(self.root / "scripts" / "scan-image.sh", FAKE_SCAN)
        (self.root / "Dockerfile").write_text("FROM scratch\n")
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        write_executable(bin_dir / "docker", FAKE_DOCKER)
        write_executable(bin_dir / "uname", FAKE_UNAME)
        self.log = self.dir / "calls.log"

    def run_script(self, *args, cwd=None, **env):
        environment = {"PATH": f"{self.dir / 'bin'}:/usr/bin:/bin", "FAKE_LOG": str(self.log), "HOME": str(self.dir)}
        environment.update({k: str(v) for k, v in env.items()})
        result = subprocess.run(["bash", str(self.root / "scripts" / "build-images.sh"), *args], capture_output=True, text=True,
                                env=environment, timeout=60, cwd=cwd)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def builds(self, calls):
        return [c for c in calls if c.startswith("docker build")]

    def test_by_default_it_builds_the_web_and_the_tools_image_tagged_dev_from_the_project_folder(self):
        result, calls = self.run_script()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.builds(calls), [
            f"docker build --target web -t uk-vote-map-web:dev {self.root}",
            f"docker build --target tools -t uk-vote-map-tools:dev {self.root}"])

    def test_one_image_can_be_chosen_and_both_flags_together_mean_both(self):
        _, web = self.run_script("--web")
        self.log.unlink()
        _, tools = self.run_script("--tools")
        self.log.unlink()
        _, both = self.run_script("--web", "--tools")

        self.assertEqual([c.split()[3] for c in self.builds(web)], ["web"])
        self.assertEqual([c.split()[3] for c in self.builds(tools)], ["tools"])
        self.assertEqual([c.split()[3] for c in self.builds(both)], ["web", "tools"])

    def test_the_tag_comes_from_the_option_then_image_tag_then_dev(self):
        _, by_env = self.run_script("--web", IMAGE_TAG="abc123")
        self.log.unlink()
        _, by_option = self.run_script("--web", "--tag", "release-1", IMAGE_TAG="abc123")

        self.assertIn("-t uk-vote-map-web:abc123 ", self.builds(by_env)[0] + " ")
        self.assertIn("-t uk-vote-map-web:release-1 ", self.builds(by_option)[0] + " ")

    def test_an_unusable_tag_is_refused_before_anything_is_built(self):
        for bad in ("", "a b", "x;reboot", "-rf", "a" * 200, "UP/DOWN"):
            if self.log.exists():
                self.log.unlink()
            result, calls = self.run_script("--tag", bad)

            self.assertEqual(result.returncode, 2, repr(bad))
            self.assertEqual(self.builds(calls), [], repr(bad))

    def test_no_cache_is_passed_on_to_every_build(self):
        _, calls = self.run_script("--no-cache")

        self.assertEqual(len(self.builds(calls)), 2)
        for build in self.builds(calls):
            self.assertIn(" --no-cache", build)

    def test_scan_scans_exactly_the_images_that_were_built_afterwards(self):
        result, calls = self.run_script("--web", "--scan", "--tag", "t1")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([c for c in calls if c.startswith("scripts/")], ["scripts/scan-image.sh uk-vote-map-web:t1"])
        self.assertLess(calls.index(self.builds(calls)[0]), calls.index("scripts/scan-image.sh uk-vote-map-web:t1"))

    def test_the_scan_result_becomes_the_exit_code_findings_1_and_could_not_run_2(self):
        for rc in (1, 2):
            if self.log.exists():
                self.log.unlink()
            result, _ = self.run_script("--scan", FAKE_SCAN_RC=rc)

            self.assertEqual(result.returncode, rc)

    def test_without_scan_nothing_is_scanned_and_the_next_steps_are_printed(self):
        result, calls = self.run_script()

        self.assertEqual([c for c in calls if c.startswith("scripts/")], [])
        self.assertIn("docker compose up -d web", result.stdout)
        self.assertIn("scan-image.sh", result.stdout)
        self.assertIn("uk-vote-map-web:dev", result.stdout)

    def test_a_failed_build_stops_the_script_and_nothing_is_scanned(self):
        result, calls = self.run_script("--scan", FAKE_BUILD_RC=1)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.builds(calls)), 1, "the second image is not built after the first failed")
        self.assertEqual([c for c in calls if c.startswith("scripts/")], [])
        self.assertNotIn("Built", result.stdout)

    def test_docker_that_cannot_be_used_is_a_clear_message_with_the_way_round_it(self):
        result, calls = self.run_script(FAKE_INFO_RC=1)

        self.assertEqual(result.returncode, 2)
        self.assertIn("sudo", result.stderr)
        self.assertEqual(self.builds(calls), [])

    def test_the_tools_image_is_refused_on_a_machine_that_is_not_arm64_and_the_web_image_still_builds(self):
        result, calls = self.run_script(FAKE_ARCH="x86_64")
        self.assertEqual(result.returncode, 2)
        self.assertIn("arm64", result.stderr)
        self.assertIn("--web", result.stderr)
        self.assertEqual(self.builds(calls), [], "nothing is built when the default would fail halfway")

        if self.log.exists():
            self.log.unlink()
        result, calls = self.run_script("--web", FAKE_ARCH="x86_64")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 1)

    def test_an_unknown_option_is_refused_and_help_prints_the_usage(self):
        result, calls = self.run_script("--frobnicate")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown option '--frobnicate'", result.stderr)
        self.assertEqual(calls, [])

        result, calls = self.run_script("--help")
        self.assertEqual(result.returncode, 0)
        for text in ("--web", "--tools", "--scan", "--no-cache", "--tag"):
            self.assertIn(text, result.stdout)
        self.assertEqual(calls, [])

    def test_it_works_from_any_folder_because_it_builds_from_the_project_root(self):
        elsewhere = self.dir / "elsewhere"
        elsewhere.mkdir()

        result, calls = self.run_script("--web", cwd=elsewhere)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.builds(calls)[0].endswith(str(self.root)))


class TheFile(unittest.TestCase):
    def test_it_is_executable_stops_on_the_first_error_and_has_valid_syntax(self):
        text = SCRIPT.read_text(encoding="utf-8")

        self.assertTrue(SCRIPT.stat().st_mode & stat.S_IXUSR)
        self.assertRegex(text, r"(?m)^set -euo pipefail$")
        self.assertEqual(subprocess.run(["bash", "-n", str(SCRIPT)]).returncode, 0)

    def test_it_never_calls_sudo_and_never_pulls_or_pushes_or_removes_anything(self):
        code = "\n".join(l for l in SCRIPT.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))

        self.assertIsNone(re.search(r"(^\s*|;\s*|&&\s*|\|\|?\s*|\$\(\s*)sudo\s", code, re.M), "sudo is only named in a hint")
        for forbidden in ("--pull", "docker push", "docker rmi", "docker system prune", "rm -", "--force"):
            self.assertNotIn(forbidden, code, forbidden)

    def test_the_images_and_tag_default_match_what_scan_image_and_compose_expect(self):
        scan = (SCRIPT.parent / "scan-image.sh").read_text(encoding="utf-8")
        compose = (SCRIPT.parent.parent / "docker-compose.yml").read_text(encoding="utf-8")
        text = SCRIPT.read_text(encoding="utf-8")

        for image in ("uk-vote-map-web", "uk-vote-map-tools"):
            self.assertIn(image, scan)
            self.assertIn(image, compose)
            self.assertIn(image, text)
        self.assertIn('IMAGE_TAG:-dev', text)
        self.assertIn('IMAGE_TAG:-dev', scan)


if __name__ == "__main__":
    unittest.main()
