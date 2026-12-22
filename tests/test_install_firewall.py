"""scripts/install-firewall.sh and deploy/uk-vote-map-firewall.service.

No systemd, root or iptables is used: the installer's test hooks (SYSTEMD_DIR and SBIN_DIR name where to write, SKIP_SYSTEMCTL=1
skips systemctl and the ownership change) send everything into a temporary folder. Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "scripts" / "install-firewall.sh"
UNIT = ROOT / "deploy" / "uk-vote-map-firewall.service"
GATEWAY = "192.0.2.10"


def setUpModule():
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("tests scripts that are not inside the image")


def env_file_value_function(path):
    text = Path(path).read_text(encoding="utf-8")
    match = re.search(r"# --- env_file_value.*?# --- end env_file_value ---", text, re.S)
    return match.group(0) if match else None


# A stand-in systemctl that records each call. FAKE_SYSTEMCTL_FAIL=<verb> makes that verb fail.
FAKE_SYSTEMCTL = """#!/usr/bin/env bash
echo "systemctl $*" >> "$FAKE_LOG"
[ -n "${FAKE_SYSTEMCTL_FAIL:-}" ] && [ "$1" = "$FAKE_SYSTEMCTL_FAIL" ] && exit 1
exit 0
"""


class InstallFirewall(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.systemd = self.tmp / "systemd"
        self.sbin = self.tmp / "sbin"
        self.log = self.tmp / "systemctl.log"

    def stub_systemctl(self):
        stub = self.tmp / "bin" / "systemctl"
        stub.parent.mkdir(exist_ok=True)
        stub.write_text(FAKE_SYSTEMCTL)
        stub.chmod(0o755)
        return stub

    def systemctl_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def checkout(self, name="checkout", env_text=None):
        folder = self.tmp / name
        (folder / "scripts").mkdir(parents=True)
        (folder / "deploy").mkdir()
        shutil.copy(ROOT / "scripts" / "firewall.sh", folder / "scripts" / "firewall.sh")
        (folder / "scripts" / "firewall.sh").chmod(0o755)
        shutil.copy(UNIT, folder / "deploy" / UNIT.name)
        (folder / "docker-compose.yml").write_text("services: {}\n")
        if env_text is not None:
            (folder / ".env").write_text(env_text)
        return folder

    def install(self, *args, umask=None, hooks=True, **extra):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), **{k: str(v) for k, v in extra.items()}}
        if hooks:
            env.update({"SYSTEMD_DIR": str(self.systemd), "SBIN_DIR": str(self.sbin), "SKIP_SYSTEMCTL": "1"})
        command = ["bash", str(INSTALLER), *map(str, args)]
        if umask:
            command = ["bash", "-c", f'umask {umask}; exec "$@"', "x", *command]
        return subprocess.run(command, capture_output=True, text=True, env=env, timeout=60)

    def written(self):
        return [p for p in self.tmp.rglob("*") if p.is_file() and (self.systemd in p.parents or self.sbin in p.parents)]

    def test_it_installs_a_root_owned_style_copy_a_unit_that_runs_that_copy_and_the_gateway_as_a_drop_in(self):
        folder = self.checkout()

        result = self.install("--dir", folder, "--gateway", GATEWAY)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        copy = self.sbin / "uk-vote-map-firewall"
        self.assertEqual(copy.read_bytes(), (folder / "scripts" / "firewall.sh").read_bytes(), "an exact copy")
        self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o755)
        self.assertFalse(copy.is_symlink(), "a link would still run the checkout's file")
        unit = (self.systemd / "uk-vote-map-firewall.service").read_text()
        self.assertIn(f"ExecStart={copy} apply", unit)
        self.assertIn(f"ExecStop={copy} remove", unit)
        self.assertNotIn(str(folder), unit, "the service never mentions the checkout")
        dropin = (self.systemd / "uk-vote-map-firewall.service.d" / "10-uk-vote-map.conf").read_text()
        self.assertEqual(dropin, f"[Service]\nEnvironment=GATEWAY_IP={GATEWAY}\n")
        self.assertIn(f"sudo {copy} status", result.stdout, "it points at the copy the service really runs")
        self.assertNotIn(f"{folder}/scripts/firewall.sh status", result.stdout)

    def test_the_gateway_comes_from_env_read_not_executed_and_an_option_overrides_it(self):
        marker = self.tmp / "executed"
        folder = self.checkout(env_text=f'PI_LAN_IP=192.0.2.5\nEVIL=$(touch {marker})\nGATEWAY_IP="198.51.100.7"  \n')

        result = self.install("--dir", folder)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("GATEWAY_IP=198.51.100.7\n", (self.systemd / "uk-vote-map-firewall.service.d" / "10-uk-vote-map.conf").read_text())
        self.assertFalse(marker.exists(), ".env is read, never run")

        result = self.install("--dir", folder, "--gateway", GATEWAY)
        self.assertIn(f"GATEWAY_IP={GATEWAY}\n", (self.systemd / "uk-vote-map-firewall.service.d" / "10-uk-vote-map.conf").read_text())

    def test_it_refuses_a_missing_or_malformed_gateway_and_writes_nothing(self):
        folder = self.checkout()
        for bad in ("none", "example.com", "192.0.2.10; reboot", "999.1.1.1", "192.0.2", ""):
            result = self.install("--dir", folder, "--gateway", bad)

            self.assertEqual(result.returncode, 2, repr(bad))
            self.assertEqual(self.written(), [], repr(bad))
        result = self.install("--dir", folder)   # no .env, no option
        self.assertEqual(result.returncode, 2)
        self.assertIn("GATEWAY_IP", result.stderr)
        self.assertEqual(self.written(), [])

    def test_it_refuses_a_folder_that_is_not_a_checkout(self):
        empty = self.tmp / "not-a-checkout"
        empty.mkdir()

        result = self.install("--dir", empty, "--gateway", GATEWAY)

        self.assertEqual(result.returncode, 2)
        self.assertIn("does not look like", result.stderr)
        self.assertEqual(self.written(), [])

    def test_a_dry_run_says_what_it_would_do_and_changes_nothing(self):
        folder = self.checkout()

        result = self.install("--dir", folder, "--gateway", GATEWAY, "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("+ ", result.stdout)
        self.assertEqual(self.written(), [])
        self.assertFalse(self.sbin.exists())

    def test_the_settings_stay_readable_by_the_ordinary_user_even_under_a_strict_umask(self):
        # deploy.sh, run as an ordinary user, compares the installed copy with the checkout's file
        folder = self.checkout()

        result = self.install("--dir", folder, "--gateway", GATEWAY, umask="077")

        self.assertEqual(result.returncode, 0, result.stderr)
        dropin_dir = self.systemd / "uk-vote-map-firewall.service.d"
        self.assertEqual(stat.S_IMODE(dropin_dir.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((dropin_dir / "10-uk-vote-map.conf").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE((self.systemd / "uk-vote-map-firewall.service").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE((self.sbin / "uk-vote-map-firewall").stat().st_mode), 0o755)

    def test_it_can_be_run_again_and_updates_the_copy(self):
        folder = self.checkout()
        self.install("--dir", folder, "--gateway", GATEWAY)
        (folder / "scripts" / "firewall.sh").write_text("#!/usr/bin/env bash\n# a newer version\n")

        result = self.install("--dir", folder, "--gateway", "198.51.100.7")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("a newer version", (self.sbin / "uk-vote-map-firewall").read_text())
        self.assertIn("198.51.100.7", (self.systemd / "uk-vote-map-firewall.service.d" / "10-uk-vote-map.conf").read_text())

    def test_a_checkout_path_with_a_space_and_a_dollar_sign_works(self):
        folder = self.checkout("my checkout $HOME")

        result = self.install("--dir", folder, "--gateway", GATEWAY)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.sbin / "uk-vote-map-firewall").exists())

    def test_an_install_folder_with_a_space_is_refused_because_the_unit_line_would_split_on_it(self):
        folder = self.checkout()
        self.sbin = self.tmp / "my sbin"

        result = self.install("--dir", folder, "--gateway", GATEWAY)

        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.written(), [])

    # --- starting the service: the rules must be applied on EVERY run, not only the first ------------------------------------
    # The unit is Type=oneshot with RemainAfterExit, so after the first run it stays "active". `systemctl enable --now` then
    # starts nothing, and a new gateway address or a new copy of firewall.sh would not be applied until a reboot.

    def run_with_systemctl(self, folder, gateway=GATEWAY, *args, **extra):
        stub = self.stub_systemctl()
        return self.install("--dir", folder, "--gateway", gateway, *args, SYSTEMCTL=stub, FAKE_LOG=self.log, **extra)

    def test_the_unit_is_enabled_and_then_restarted_so_new_settings_are_applied(self):
        folder = self.checkout()

        result = self.run_with_systemctl(folder)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.systemctl_calls(), ["systemctl daemon-reload",
                                                  "systemctl enable uk-vote-map-firewall.service",
                                                  "systemctl restart uk-vote-map-firewall.service"])

    def test_it_does_not_rely_on_enable_now_which_starts_nothing_for_a_unit_that_is_already_active(self):
        folder = self.checkout()

        self.run_with_systemctl(folder)

        self.assertFalse(any("--now" in call for call in self.systemctl_calls()), self.systemctl_calls())

    def test_running_it_again_with_another_gateway_restarts_the_service_again(self):
        folder = self.checkout()
        self.run_with_systemctl(folder)

        result = self.run_with_systemctl(folder, "198.51.100.7")

        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.systemctl_calls()
        self.assertEqual(len(calls), 6, calls)
        self.assertEqual(calls[-1], "systemctl restart uk-vote-map-firewall.service")
        self.assertIn("GATEWAY_IP=198.51.100.7", (self.systemd / "uk-vote-map-firewall.service.d" / "10-uk-vote-map.conf").read_text())

    def test_a_service_that_fails_to_start_is_reported_with_the_journal_command_and_fails_the_install(self):
        folder = self.checkout()

        result = self.run_with_systemctl(folder, FAKE_SYSTEMCTL_FAIL="restart")

        self.assertEqual(result.returncode, 1)
        self.assertIn("journalctl -u uk-vote-map-firewall.service", result.stderr)
        self.assertNotIn("Firewall installed", result.stdout, "it must not claim success")

    def test_a_dry_run_shows_the_systemctl_steps_but_runs_none(self):
        folder = self.checkout()

        result = self.run_with_systemctl(folder, GATEWAY, "--dry-run")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("+ systemctl restart uk-vote-map-firewall.service", result.stdout)
        self.assertEqual(self.systemctl_calls(), [])

    def test_without_the_test_hooks_it_needs_root_and_says_so(self):
        if os.geteuid() == 0:
            self.skipTest("running as root")
        folder = self.checkout()

        result = self.install("--dir", folder, "--gateway", GATEWAY, hooks=False)

        self.assertEqual(result.returncode, 2)
        self.assertIn("root", result.stderr)

    def test_an_unknown_option_is_refused(self):
        result = self.install("--frobnicate")

        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown argument", result.stderr)


class TheFiles(unittest.TestCase):
    def test_the_unit_is_a_template_that_runs_the_installed_copy_as_root_and_never_a_file_of_the_checkout(self):
        text = UNIT.read_text(encoding="utf-8")
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))

        self.assertIn("ExecStart=@FIREWALL@ apply", code)
        self.assertIn("ExecStop=@FIREWALL@ remove", code)
        self.assertNotIn("@APP_DIR@", text)
        self.assertNotRegex(code, r"(?m)^User=", "root, for iptables")
        self.assertNotRegex(code, r"/opt/|/home/", "no path of anyone's machine")
        self.assertIn("PartOf=docker.service", code, "the rules come back when Docker restarts")
        self.assertIn("After=docker.service", code)
        self.assertIn("WantedBy=multi-user.target", code)

    def test_the_installer_and_deploy_sh_read_env_files_with_the_same_code(self):
        deploy = env_file_value_function(ROOT / "deploy.sh")
        installer = env_file_value_function(INSTALLER)

        self.assertIsNotNone(deploy, "deploy.sh marks its env_file_value function")
        self.assertIsNotNone(installer, "install-firewall.sh marks its env_file_value function")
        self.assertEqual(deploy, installer)

    def test_the_installer_is_executable_stops_on_the_first_error_and_has_valid_syntax(self):
        text = INSTALLER.read_text(encoding="utf-8")

        self.assertTrue(INSTALLER.stat().st_mode & stat.S_IXUSR)
        self.assertRegex(text, r"(?m)^set -euo pipefail$")
        self.assertEqual(subprocess.run(["bash", "-n", str(INSTALLER)]).returncode, 0)
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(code, r"(?m)(^\s*|;\s*|&&\s*|\|\|?\s*|\$\(\s*)(source|eval)\s", "the installer runs as root: it never runs .env")


if __name__ == "__main__":
    unittest.main()
