"""Behavioural tests of deploy.sh using FAKE `git` and `docker` programs (first on PATH) that record every call.

No Docker, git remote or network is used. Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "deploy.sh"


def setUpModule():
    # The image build runs the Python tests inside the tools image (IN_IMAGE_BUILD=1), which deliberately has no deploy.sh.
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("tests deploy.sh, which is not inside the image")

FAKE_GIT = r"""#!/usr/bin/env bash
echo "git $*" >> "$FAKE_LOG"
case "$1" in
  pull)      # FAKE_PULL_REWRITE: the pull replaces deploy.sh with a new version, as a real pull of a changed script would
             if [ -n "${FAKE_PULL_REWRITE:-}" ]; then printf '#!/usr/bin/env bash\necho "new script ran with: $*"\n' > "$FAKE_PULL_REWRITE"; fi
             exit "${FAKE_PULL_RC:-0}" ;;
  rev-parse) echo "${FAKE_COMMIT:-abc123def456}" ; exit 0 ;;
  status)    [ -n "${FAKE_DIRTY:-}" ] && echo " M something" ; exit 0 ;;
esac
exit 0
"""

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $* [IMAGE_TAG=${IMAGE_TAG:-unset}]" >> "$FAKE_LOG"
case "$1" in
  inspect)
    case "$*" in
      *Config.Image*)  [ -n "${FAKE_PREVIOUS:-}" ] && echo "uk-vote-map-web:${FAKE_PREVIOUS}" || exit 1 ; exit 0 ;;
      *Health*)        echo "${FAKE_HEALTH:-healthy}" ; exit 0 ;;
    esac ;;
  compose)
    case "$2" in
      build) exit "${FAKE_BUILD_RC:-0}" ;;
      logs)  echo "fake log line from web" ; exit 0 ;;
      ps)    echo "NAME STATUS uk-vote-map healthy" ; exit 0 ;;
    esac ;;
esac
exit 0
"""


# The two scanners deploy.sh calls (scripts/security-scan.sh on the source, scripts/scan-image.sh on the built image). Real ones need
# Docker and the network; these only record the call and exit with the code the test asks for.
FAKE_SOURCE_SCAN = '#!/usr/bin/env bash\necho "scripts/security-scan.sh${*:+ $*}" >> "$FAKE_LOG"\nexit "${FAKE_SOURCE_SCAN_RC:-0}"\n'
FAKE_IMAGE_SCAN = '#!/usr/bin/env bash\necho "scripts/scan-image.sh${*:+ $*}" >> "$FAKE_LOG"\nexit "${FAKE_IMAGE_SCAN_RC:-0}"\n'


def write_executable(path, body):
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class DeployScript(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.app = self.dir / "app"
        self.app.mkdir()
        shutil.copy(SCRIPT, self.app / "deploy.sh")
        (self.app / "scripts").mkdir()
        write_executable(self.app / "scripts" / "security-scan.sh", FAKE_SOURCE_SCAN)
        write_executable(self.app / "scripts" / "scan-image.sh", FAKE_IMAGE_SCAN)
        (self.app / "scripts" / "firewall.sh").write_text("#!/usr/bin/env bash\n# the checkout's firewall script\n")
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        for name, body in (("git", FAKE_GIT), ("docker", FAKE_DOCKER)):
            program = bin_dir / name
            program.write_text(body)
            program.chmod(program.stat().st_mode | stat.S_IEXEC)
        self.certs = self.dir / "certs"
        self.certs.mkdir()
        (self.certs / "app.crt").write_text("crt")
        (self.certs / "app.key").write_text("key")
        self.site_out = self.dir / "site"
        (self.site_out / "data").mkdir(parents=True)
        (self.site_out / "data" / "meta.json").write_text("{}")
        self.write_env()
        self.log = self.dir / "calls.log"

    def write_env(self, **overrides):
        values = {"PI_LAN_IP": "192.0.2.10", "TLS_CERT_DIR": str(self.certs), "SITE_OUT": str(self.site_out)}
        values.update(overrides)
        (self.app / ".env").write_text("".join(f"{k}={v}\n" for k, v in values.items() if v is not None))
        (self.app / ".env").chmod(0o600)   # deploy.sh refuses a .env that other users can change

    def run_script(self, *args, cwd=None, app=None, **env):
        environment = {"PATH": f"{self.dir / 'bin'}:/usr/bin:/bin", "FAKE_LOG": str(self.log), "HOME": str(self.dir),
                       "DEPLOY_WAIT_TRIES": "2", "DEPLOY_WAIT_SECONDS": "0"}
        environment.update({k: str(v) for k, v in env.items()})
        script = (app or self.app) / "deploy.sh"
        result = subprocess.run(["bash", str(script), *args], capture_output=True, text=True, env=environment, timeout=60,
                                cwd=cwd)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def test_a_good_deploy_pulls_builds_the_web_image_tagged_with_the_commit_starts_it_and_reports_healthy(self):
        result, calls = self.run_script(FAKE_PREVIOUS="oldtag00000")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        steps = [c.split(" [")[0] for c in calls if c.startswith(("git pull", "docker compose build", "docker compose up"))]
        self.assertEqual(steps, ["git pull --ff-only", "docker compose build web", "docker compose up -d web"])
        for call in calls:
            if call.startswith(("docker compose build", "docker compose up")):
                self.assertIn("[IMAGE_TAG=abc123def456]", call, "the image is tagged with the commit")
        self.assertIn("Deployed uk-vote-map-web:abc123def456", result.stdout)
        self.assertNotIn("warning", result.stderr, "with the data folder from .env in place there is nothing to warn about")

    def test_the_rollback_command_for_the_previous_version_is_printed(self):
        result, _ = self.run_script(FAKE_PREVIOUS="oldtag00000")

        self.assertIn("IMAGE_TAG=oldtag00000 docker compose up -d --no-build web", result.stdout)

    def test_with_no_earlier_version_it_says_there_is_nothing_to_roll_back_to(self):
        result, _ = self.run_script()

        self.assertEqual(result.returncode, 0)
        self.assertIn("nothing to roll back to", result.stdout)
        self.assertNotIn("docker compose up -d --no-build", result.stdout)

    def test_uncommitted_changes_are_flagged_in_the_tag_and_with_a_warning(self):
        result, calls = self.run_script(FAKE_DIRTY="1")

        self.assertEqual(result.returncode, 0)
        self.assertTrue(any("[IMAGE_TAG=abc123def456-dirty]" in c for c in calls if c.startswith("docker compose build")))
        self.assertIn("uncommitted changes", result.stderr)

    def test_without_an_env_file_nothing_is_run(self):
        (self.app / ".env").unlink()

        result, calls = self.run_script()

        self.assertEqual(result.returncode, 1)
        self.assertIn("no .env", result.stderr)
        self.assertIn("Copy .env.example", result.stderr)
        self.assertEqual(calls, [])

    def test_a_missing_certificate_or_key_stops_it_before_the_code_is_touched(self):
        for victim in ("app.crt", "app.key"):
            path = self.certs / victim
            keep = path.read_text()
            path.unlink()
            result, calls = self.run_script()
            path.write_text(keep)

            self.assertEqual(result.returncode, 1, victim)
            self.assertIn(victim, result.stderr)
            self.assertEqual(calls, [], f"nothing is pulled or built when {victim} is missing")

    def test_an_unset_certificate_folder_is_a_clear_error(self):
        self.write_env(TLS_CERT_DIR=None)

        result, calls = self.run_script()

        self.assertEqual(result.returncode, 1)
        self.assertIn("TLS_CERT_DIR", result.stderr)
        self.assertEqual(calls, [])

    def test_a_pull_that_cannot_fast_forward_stops_before_building(self):
        result, calls = self.run_script(FAKE_PULL_RC=1)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([c for c in calls if c.startswith("docker")], [])

    def test_a_failed_build_stops_before_starting_anything(self):
        result, calls = self.run_script(FAKE_BUILD_RC=1)

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(c.startswith("docker compose up") for c in calls), "the old container keeps running")

    def test_an_unhealthy_container_fails_the_deploy_shows_the_logs_and_the_hints(self):
        result, calls = self.run_script(FAKE_HEALTH="unhealthy", FAKE_PREVIOUS="oldtag00000")

        self.assertEqual(result.returncode, 1)
        self.assertIn("'unhealthy'", result.stderr)
        self.assertIn("fake log line from web", result.stderr)
        self.assertTrue(any(c.startswith("docker compose logs --tail 30 web") for c in calls))
        self.assertIn("user 101", result.stderr, "the usual cause: the key is unreadable by the container's user")
        self.assertIn("IMAGE_TAG=oldtag00000 docker compose up -d --no-build web", result.stderr)
        self.assertNotIn("Deployed", result.stdout)

    def test_it_stops_waiting_the_moment_the_container_is_unhealthy_but_keeps_waiting_while_it_is_starting(self):
        _, unhealthy = self.run_script(FAKE_HEALTH="unhealthy", DEPLOY_WAIT_TRIES=5)
        self.log.unlink()
        _, starting = self.run_script(FAKE_HEALTH="starting", DEPLOY_WAIT_TRIES=5)

        self.assertEqual(len([c for c in unhealthy if "Health" in c]), 1)
        self.assertEqual(len([c for c in starting if "Health" in c]), 5)

    def test_a_container_that_never_becomes_healthy_in_time_fails_too(self):
        result, _ = self.run_script(FAKE_HEALTH="starting")

        self.assertEqual(result.returncode, 1)
        self.assertIn("'starting'", result.stderr)

    def test_a_missing_data_folder_is_a_warning_not_a_failure(self):
        (self.site_out / "data" / "meta.json").unlink()

        result, _ = self.run_script()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("meta.json", result.stderr)
        self.assertIn("map data", result.stderr)

    def test_the_data_folder_comes_from_site_out_in_env_and_defaults_to_data_site(self):
        self.write_env(SITE_OUT=None)
        (self.app / "data" / "site" / "data").mkdir(parents=True)
        (self.app / "data" / "site" / "data" / "meta.json").write_text("{}")

        result, _ = self.run_script()

        self.assertEqual(result.returncode, 0)
        self.assertNotIn("meta.json", result.stderr, "the default ./data/site/data was found")

    # --- the security gate -------------------------------------------------------------------------------------------------

    def test_the_gate_runs_in_order_pull_then_source_scan_then_build_then_image_scan_then_start(self):
        result, calls = self.run_script()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        steps = [c.split(" [")[0] for c in calls
                 if c.startswith(("git pull", "scripts/", "docker compose build", "docker compose up"))]
        self.assertEqual(steps, ["git pull --ff-only", "scripts/security-scan.sh", "docker compose build web",
                                 "scripts/scan-image.sh uk-vote-map-web:abc123def456", "docker compose up -d web"])

    def test_the_image_scan_is_given_the_image_that_was_just_built_not_a_default_tag(self):
        _, calls = self.run_script(FAKE_DIRTY="1")

        self.assertIn("scripts/scan-image.sh uk-vote-map-web:abc123def456-dirty", calls)

    def test_a_source_scan_with_findings_stops_everything_before_the_build(self):
        result, calls = self.run_script(FAKE_SOURCE_SCAN_RC=1, FAKE_PREVIOUS="oldtag00000")

        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(c.startswith("docker compose") for c in calls), "nothing is built or started")
        self.assertIn("nothing was built or started", result.stderr)
        self.assertIn("--no-scan", result.stderr, "the refusal says how to deploy anyway")
        self.assertNotIn("Deployed", result.stdout)

    def test_a_source_scanner_that_could_not_run_blocks_the_deploy_too(self):
        result, calls = self.run_script(FAKE_SOURCE_SCAN_RC=2)

        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(c.startswith("docker compose") for c in calls), "an incomplete scan is never a pass")
        self.assertIn("could not run", result.stderr)

    def test_an_image_scan_with_findings_builds_but_never_starts_the_new_version(self):
        result, calls = self.run_script(FAKE_IMAGE_SCAN_RC=1, FAKE_PREVIOUS="oldtag00000")

        self.assertEqual(result.returncode, 1)
        self.assertTrue(any(c.startswith("docker compose build") for c in calls))
        self.assertFalse(any(c.startswith("docker compose up") for c in calls), "the running version is untouched")
        self.assertIn("NOT started", result.stderr)
        self.assertIn("--no-scan", result.stderr)
        self.assertNotIn("Deployed", result.stdout)

    def test_an_image_scanner_that_could_not_run_blocks_the_start_too(self):
        result, calls = self.run_script(FAKE_IMAGE_SCAN_RC=2)

        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(c.startswith("docker compose up") for c in calls))
        self.assertIn("could not run", result.stderr)

    def test_scan_only_builds_and_scans_but_does_not_start(self):
        result, calls = self.run_script("--scan-only", FAKE_PREVIOUS="oldtag00000")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any(c.startswith("scripts/security-scan.sh") for c in calls))
        self.assertTrue(any(c.startswith("scripts/scan-image.sh") for c in calls))
        self.assertTrue(any(c.startswith("docker compose build") for c in calls))
        self.assertFalse(any(c.startswith("docker compose up") for c in calls))
        self.assertIn("IMAGE_TAG=abc123def456 docker compose up -d --no-build web", result.stdout, "it says how to start it")

    def test_no_scan_skips_both_scanners_and_says_so_loudly(self):
        result, calls = self.run_script("--no-scan")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(any(c.startswith("scripts/") for c in calls))
        self.assertTrue(any(c.startswith("docker compose up") for c in calls))
        self.assertIn("SKIPPED", result.stderr)

    def test_an_unknown_option_is_refused_before_anything_runs(self):
        result, calls = self.run_script("--scan-onyl")

        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown option '--scan-onyl'", result.stderr)
        self.assertEqual(calls, [])

    # --- --allow-image-findings: both scans still run, only the image scan's FINDINGS may be let through --------------------------

    def test_allowing_image_findings_deploys_anyway_but_runs_both_scans_and_says_so(self):
        result, calls = self.run_script("--allow-image-findings", FAKE_IMAGE_SCAN_RC=1)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any(c.startswith("scripts/security-scan.sh") for c in calls), "the source scan still runs")
        self.assertTrue(any(c.startswith("scripts/scan-image.sh") for c in calls), "the image scan still runs, so its output is shown")
        self.assertTrue(any(c.startswith("docker compose up") for c in calls))
        self.assertIn("image scan reported findings", result.stderr)
        self.assertIn("--allow-image-findings", result.stderr)
        self.assertIn("Deployed", result.stdout)

    def test_allowing_image_findings_does_not_let_an_image_scan_that_could_not_run_through(self):
        result, calls = self.run_script("--allow-image-findings", FAKE_IMAGE_SCAN_RC=2)

        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(c.startswith("docker compose up") for c in calls), "an incomplete scan is never a pass")
        self.assertIn("could not run", result.stderr)
        self.assertNotIn("Deployed", result.stdout)

    def test_allowing_image_findings_never_covers_the_source_scan(self):
        for rc in (1, 2):
            if self.log.exists():
                self.log.unlink()
            result, calls = self.run_script("--allow-image-findings", FAKE_SOURCE_SCAN_RC=rc)

            self.assertEqual(result.returncode, 1, f"source scan rc {rc}")
            self.assertFalse(any(c.startswith("docker compose") for c in calls), "nothing is built or started")
            self.assertIn("source scan", result.stderr)

    def test_a_clean_image_scan_with_the_flag_prints_no_warning(self):
        result, _ = self.run_script("--allow-image-findings")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("image scan reported findings", result.stderr)

    def test_a_refused_image_scan_names_the_narrow_flag_before_the_one_that_skips_everything(self):
        result, _ = self.run_script(FAKE_IMAGE_SCAN_RC=1)

        self.assertEqual(result.returncode, 1)
        self.assertIn("--allow-image-findings", result.stderr)
        self.assertIn("--no-scan", result.stderr)
        self.assertLess(result.stderr.index("--allow-image-findings"), result.stderr.index("--no-scan"))

    def test_a_scanner_that_could_not_run_is_not_offered_the_narrow_flag_because_it_would_not_help(self):
        result, _ = self.run_script(FAKE_IMAGE_SCAN_RC=2)

        self.assertEqual(result.returncode, 1)
        self.assertNotIn("--allow-image-findings", result.stderr)
        self.assertIn("--no-scan", result.stderr)

    def test_allowing_image_findings_with_scan_only_still_does_not_start(self):
        result, calls = self.run_script("--scan-only", "--allow-image-findings", FAKE_IMAGE_SCAN_RC=1)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(any(c.startswith("docker compose up") for c in calls))

    def test_the_help_text_describes_the_flag(self):
        result, _ = self.run_script("--help")

        self.assertEqual(result.returncode, 0)
        self.assertIn("--allow-image-findings", result.stdout)
        self.assertIn("source scan still runs", result.stdout)

    # --- reading .env, and starting again after the pull -------------------------------------------------------------------

    def test_env_is_read_not_executed(self):
        marker = self.dir / "executed"
        with open(self.app / ".env", "a") as env:
            env.write(f"EVIL=$(touch {marker})\ntouch {marker}\n`touch {marker}`\n")

        result, _ = self.run_script()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(marker.exists(), "nothing in .env is run")

    def test_env_values_are_read_the_way_docker_compose_reads_them(self):
        spaced = self.dir / "cert folder"
        spaced.mkdir()
        (spaced / "app.crt").write_text("crt")
        (spaced / "app.key").write_text("key")
        # the last line wins (the first one here names a folder that does not exist); quotes are removed; a trailing comment
        # after an unquoted value is dropped
        self.write_env(TLS_CERT_DIR=self.dir / "no-such-folder")
        with open(self.app / ".env", "a") as env:
            env.write(f'TLS_CERT_DIR="{spaced}"\n')
        result, _ = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        self.write_env(TLS_CERT_DIR=f"{self.certs}   # the certificates")
        result, _ = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        self.write_env(TLS_CERT_DIR=f"'{spaced}'")
        result, _ = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_an_env_file_that_other_users_can_change_is_refused_before_anything_runs(self):
        for mode in (0o664, 0o666, 0o620, 0o602):
            (self.app / ".env").chmod(mode)
            if self.log.exists():
                self.log.unlink()
            result, calls = self.run_script()

            self.assertEqual(result.returncode, 1, oct(mode))
            self.assertIn("chmod 600 .env", result.stderr, oct(mode))
            self.assertEqual(calls, [], oct(mode))

    def test_an_env_file_only_the_owner_can_change_but_others_can_read_is_accepted(self):
        (self.app / ".env").chmod(0o644)

        result, _ = self.run_script()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_after_a_pull_it_starts_again_from_the_updated_file(self):
        # The fake pull replaces deploy.sh with a new version. The old copy must not carry on reading its remaining lines.
        result, calls = self.run_script(FAKE_PULL_REWRITE=self.app / "deploy.sh")

        self.assertIn("new script ran with: --pulled", result.stdout)
        self.assertEqual([c for c in calls if c.startswith(("docker", "scripts/"))], [], "the old script stopped at the pull")

    def test_it_pulls_only_once_even_though_it_starts_itself_again(self):
        _, calls = self.run_script("--scan-only")

        self.assertEqual([c for c in calls if c.startswith("git pull")], ["git pull --ff-only"])

    def test_it_works_started_from_another_folder_and_from_a_path_with_a_space_and_a_dollar(self):
        odd = self.dir / "my app $HOME"
        shutil.copytree(self.app, odd)
        elsewhere = self.dir / "elsewhere"
        elsewhere.mkdir()

        result, calls = self.run_script(app=odd, cwd=elsewhere)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any(c.startswith("scripts/scan-image.sh") for c in calls))
        self.assertTrue(any(c.startswith("docker compose up") for c in calls))

    # --- the firewall's root-owned copy ---------------------------------------------------------------------------------------

    def firewall_copy(self, body):
        sbin = self.dir / "sbin"
        sbin.mkdir(exist_ok=True)
        (sbin / "uk-vote-map-firewall").write_text(body)
        return sbin

    def test_it_says_so_when_the_installed_firewall_copy_differs_from_the_checkouts_script(self):
        (self.app / "scripts" / "firewall.sh").write_text("#!/usr/bin/env bash\n# new\n")
        sbin = self.firewall_copy("#!/usr/bin/env bash\n# old\n")

        result, _ = self.run_script(SBIN_DIR=sbin)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("differs from the installed copy", result.stderr)
        self.assertIn("scripts/install-firewall.sh", result.stderr)

    def test_it_stays_quiet_when_the_copy_is_current_or_no_firewall_was_installed(self):
        (self.app / "scripts" / "firewall.sh").write_text("#!/usr/bin/env bash\n# same\n")
        current = self.firewall_copy("#!/usr/bin/env bash\n# same\n")
        result, _ = self.run_script(SBIN_DIR=current)
        self.assertNotIn("firewall", result.stderr)

        result, _ = self.run_script(SBIN_DIR=self.dir / "nowhere")
        self.assertNotIn("firewall", result.stderr)

    def test_it_never_uses_sudo_or_removes_anything(self):
        text = "\n".join(l for l in SCRIPT.read_text().splitlines() if not l.lstrip().startswith("#"))   # the code, not the comments

        # sudo as a COMMAND: a hint printed for the user may name it
        self.assertIsNone(re.search(r"(?m)(^\s*|;\s*|&&\s*|\|\|?\s*|\bthen\s+|\bdo\s+|\$\(\s*)sudo\s", text), "sudo is called")
        for forbidden in ("rm -", "docker system prune", "docker rmi", "--force"):
            self.assertNotIn(forbidden, text, forbidden)

    def test_it_never_sources_or_evals_anything(self):
        text = "\n".join(l for l in SCRIPT.read_text().splitlines() if not l.lstrip().startswith("#"))

        # `source`, `eval` and the dot command, where a command may start (the English word inside a message does not count)
        command_position = re.compile(r"(?m)(^|[;&|({]|\bthen\b|\bdo\b)\s*(source|eval|\.)\s+\S")
        self.assertIsNone(command_position.search(text), command_position.search(text))
        self.assertIsNotNone(command_position.search("set -a; source ./.env; set +a"), "the check itself catches the old line")


if __name__ == "__main__":
    unittest.main()
