"""scripts/make-cert.sh (behaviour, with a FAKE openssl first on PATH) and deploy/nginx-gateway-uk-vote-map.conf (static checks).

No real certificate is made and no nginx is run. Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "make-cert.sh"
GATEWAY = ROOT / "deploy" / "nginx-gateway-uk-vote-map.conf"
CERT_NAME = "uk-vote-map.internal"   # the fixed name make-cert.sh adds to every certificate (".internal" is reserved for private use)

FAKE_OPENSSL = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
if [ "${FAKE_RC:-0}" -ne 0 ]; then
  # a real openssl can fail after it has already written the key: leave one behind so the cleanup is exercised
  while [ "$#" -gt 0 ]; do [ "$1" = "-keyout" ] && : > "$2"; shift; done
  echo "boom from openssl" >&2
  exit "$FAKE_RC"
fi
while [ "$#" -gt 0 ]; do
  case "$1" in -keyout) : > "$2" ;; -out) : > "$2" ;; esac
  shift
done
exit 0
"""


class MakeCertScript(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        fake = self.dir / "bin" / "openssl"
        fake.parent.mkdir()
        fake.write_text(FAKE_OPENSSL)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.log = self.dir / "openssl.log"
        self.certs = self.dir / "certs"

    def run_script(self, *args, cwd=None, **env):
        environment = {"PATH": f"{self.dir / 'bin'}:/usr/bin:/bin", "FAKE_LOG": str(self.log), "HOME": str(self.dir)}
        environment.update({k: str(v) for k, v in env.items()})
        result = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=environment, timeout=60,
                                cwd=cwd)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def test_every_folder_it_creates_can_be_entered_by_the_container_user_parents_included(self):
        nested = self.dir / "made" / "for" / "certs"
        result, _ = self.run_script(nested, "192.0.2.10")
        self.assertEqual(result.returncode, 0, result.stderr)
        for folder in (self.dir / "made", self.dir / "made" / "for", nested):
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o755, folder)

    def test_a_folder_it_may_not_create_is_a_clear_error_with_the_command_to_make_it(self):
        locked = self.dir / "locked"
        locked.mkdir(mode=0o555)
        try:
            if os.access(locked, os.W_OK):
                self.skipTest("running as root: every folder is writable")
            result, calls = self.run_script(locked / "certs", "192.0.2.10")
            self.assertEqual(result.returncode, 1)
            self.assertIn(f'sudo install -d -m 755 -o "$USER" {locked / "certs"}', result.stderr)
            self.assertEqual(calls, [], "openssl is never run")
        finally:
            locked.chmod(0o755)

    def test_it_makes_app_crt_and_app_key_in_the_folder_for_a_lan_address(self):
        result, calls = self.run_script(self.certs, "192.0.2.10")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertIn("req -x509", call)
        self.assertIn("-newkey rsa:3072", call)
        self.assertIn("-nodes", call)
        self.assertIn(f"-keyout {self.certs}/app.key", call)
        self.assertIn(f"-out {self.certs}/app.crt", call)
        self.assertIn("subjectAltName=IP:192.0.2.10", call)
        self.assertIn("-subj /CN=192.0.2.10", call)
        self.assertTrue((self.certs / "app.key").exists() and (self.certs / "app.crt").exists())

    def test_a_host_name_is_a_dns_name_not_an_ip(self):
        _, calls = self.run_script(self.certs, "pi.home.arpa")

        self.assertIn("subjectAltName=DNS:pi.home.arpa", calls[0])

    def san_of(self, calls):
        match = re.search(r"subjectAltName=(\S+)", calls[0])
        self.assertIsNotNone(match, calls[0])
        return match.group(1).split(",")

    def test_the_certificate_also_carries_the_fixed_name_the_proxy_example_checks_against(self):
        # An address alone is matched differently by different Nginx and OpenSSL versions; a fixed name works on all of them.
        for given, expected in (("192.0.2.10", ["IP:192.0.2.10", f"DNS:{CERT_NAME}"]),
                                ("pi.home.arpa", ["DNS:pi.home.arpa", f"DNS:{CERT_NAME}"]),
                                (CERT_NAME, [f"DNS:{CERT_NAME}"])):
            if self.log.exists():
                self.log.unlink()
            shutil.rmtree(self.certs, ignore_errors=True)
            _, calls = self.run_script(self.certs, given)

            self.assertEqual(self.san_of(calls), expected, given)

    def test_the_proxy_example_checks_exactly_the_name_that_make_cert_puts_in_the_certificate(self):
        _, calls = self.run_script(self.certs, "192.0.2.10")
        example = "\n".join(l.split("#", 1)[0] for l in GATEWAY.read_text(encoding="utf-8").splitlines())
        match = re.search(r"proxy_ssl_name\s+(\S+?)\s*;", example)

        self.assertIsNotNone(match, "the example sets proxy_ssl_name")
        self.assertIn(f"DNS:{match.group(1)}", self.san_of(calls))

    def test_the_key_is_never_world_readable_and_the_next_step_is_printed_not_run(self):
        result, _ = self.run_script(self.certs, "192.0.2.10")

        mode = stat.S_IMODE((self.certs / "app.key").stat().st_mode)
        self.assertEqual(mode & 0o007, 0, f"the key is readable by everyone: {oct(mode)}")
        crt = stat.S_IMODE((self.certs / "app.crt").stat().st_mode)
        self.assertEqual(crt & 0o004, 0o004, f"the container's user must be able to read the certificate: {oct(crt)}")
        folder = stat.S_IMODE(self.certs.stat().st_mode)
        self.assertEqual(folder & 0o005, 0o005, f"the container's user (101) must be able to enter the folder: {oct(folder)}")
        self.assertEqual(folder & 0o002, 0, f"the folder is writable by everyone: {oct(folder)}")
        self.assertIn("sudo chown root:101", result.stdout)
        self.assertIn("sudo chmod 640", result.stdout)
        self.assertIn(str(self.certs / "app.key"), result.stdout)
        self.assertNotIn("sudo", (self.log.read_text() if self.log.exists() else ""), "the script itself never uses sudo")

    def test_a_folder_that_already_exists_keeps_its_permissions(self):
        self.certs.mkdir(mode=0o750)
        self.certs.chmod(0o750)

        result, _ = self.run_script(self.certs, "192.0.2.10")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(stat.S_IMODE(self.certs.stat().st_mode), 0o750, "someone else's folder is not changed")

    def test_an_existing_key_is_never_overwritten(self):
        self.certs.mkdir()
        (self.certs / "app.key").write_text("PRECIOUS")

        result, calls = self.run_script(self.certs, "192.0.2.10")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(calls, [])
        self.assertEqual((self.certs / "app.key").read_text(), "PRECIOUS")
        self.assertIn("already exists", result.stderr)

    def test_an_existing_certificate_alone_also_stops_it(self):
        self.certs.mkdir()
        (self.certs / "app.crt").write_text("X")

        result, calls = self.run_script(self.certs, "192.0.2.10")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(calls, [])

    def test_missing_or_odd_arguments_are_refused_before_anything_is_made(self):
        for args in ((), (str(self.certs),), (str(self.certs), "bad name;rm -rf"), (str(self.certs), "10.0.0.1", "abc"),
                     (str(self.certs), "10.0.0.1", "0")):
            result, calls = self.run_script(*args)
            self.assertEqual(result.returncode, 2, f"{args}: {result.stderr}")
            self.assertEqual(calls, [], args)
            self.assertFalse(self.certs.exists(), args)

    def test_the_validity_can_be_set_and_defaults_to_ten_years(self):
        _, default = self.run_script(self.certs, "10.0.0.5")
        self.assertIn("-days 3650", default[0])
        other = self.dir / "other"
        _, custom = self.run_script(other, "10.0.0.5", "400")
        self.assertIn("-days 400", custom[1])

    def test_a_failing_openssl_is_reported_and_leaves_no_half_made_files(self):
        result, calls = self.run_script(self.certs, "192.0.2.10", FAKE_RC=1)

        self.assertEqual(len(calls), 1, "openssl did run (and left a key behind, as a real failure can)")
        self.assertEqual(result.returncode, 1)
        self.assertIn("boom from openssl", result.stderr, "the reason openssl gave is shown, not swallowed")
        self.assertFalse((self.certs / "app.key").exists())
        self.assertFalse((self.certs / "app.crt").exists())

    def test_a_failing_openssl_removes_the_folders_it_created_but_never_ones_that_were_there(self):
        nested = self.dir / "made" / "for" / "certs"
        result, _ = self.run_script(nested, "192.0.2.10", FAKE_RC=1)
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.dir / "made").exists(), "every folder it made is gone")
        self.assertTrue(self.dir.exists())
        self.certs.mkdir()
        result, _ = self.run_script(self.certs, "192.0.2.10", FAKE_RC=1)
        self.assertTrue(self.certs.is_dir(), "a folder that was already there is kept")

    def test_a_folder_given_with_dot_parts_or_a_leading_dash_is_refused_and_nothing_is_touched(self):
        existing = self.dir / "existing"
        existing.mkdir()
        (existing / "app.key").write_text("an existing key")
        for bad in ("missing/../existing", "./a/./b", "-d"):
            result, calls = self.run_script(bad, "192.0.2.10", FAKE_RC=1, cwd=self.dir)
            self.assertEqual(result.returncode, 2, bad)
            self.assertIn("without", result.stderr, bad)
            self.assertEqual(calls, [], f"{bad}: openssl is never run")
        self.assertEqual((existing / "app.key").read_text(), "an existing key")
        self.assertFalse((self.dir / "missing").exists())
        self.assertFalse((self.dir / "a").exists())

    def test_the_commands_it_prints_quote_a_path_with_spaces(self):
        spaced = self.dir / "my certs"
        result, _ = self.run_script(spaced, "192.0.2.10")
        self.assertEqual(result.returncode, 0, result.stderr)
        quoted = shlex.quote(str(spaced / "app.key"))
        self.assertIn(f"sudo chown root:101 {quoted} && sudo chmod 640 {quoted}", result.stdout)
        locked = self.dir / "locked"
        locked.mkdir(mode=0o555)
        try:
            if os.access(locked, os.W_OK):
                self.skipTest("running as root: every folder is writable")
            result, _ = self.run_script(locked / "my certs", "192.0.2.10")
            self.assertIn(f'sudo install -d -m 755 -o "$USER" {shlex.quote(str(locked / "my certs"))}', result.stderr)
        finally:
            locked.chmod(0o755)

    def test_a_missing_openssl_is_a_clear_message(self):
        environment = {"PATH": "/nonexistent", "HOME": str(self.dir)}
        result = subprocess.run(["/bin/bash", str(SCRIPT), str(self.certs), "192.0.2.10"], capture_output=True, text=True,
                                env=environment, timeout=60)

        self.assertEqual(result.returncode, 2)
        self.assertIn("openssl", result.stderr)


class GatewayExample(unittest.TestCase):
    def setUp(self):
        self.raw = GATEWAY.read_text(encoding="utf-8")
        self.text = "\n".join(line.split("#", 1)[0] for line in self.raw.splitlines())

    def test_it_forwards_over_https_to_the_pis_published_port_and_never_plain_http(self):
        self.assertRegex(self.text, r"proxy_pass\s+https://<pi-lan-ip>:8088\s*;")
        self.assertNotRegex(self.text, r"proxy_pass\s+http://")

    def test_it_checks_the_certificate_of_the_machine_it_forwards_to_by_default(self):
        self.assertRegex(self.text, r"proxy_ssl_verify\s+on\s*;")
        self.assertNotRegex(self.text, r"proxy_ssl_verify\s+off")
        self.assertRegex(self.text, r"proxy_ssl_trusted_certificate\s+\S+\.crt\s*;")
        self.assertRegex(self.text, r"proxy_ssl_name\s+\S+\s*;")
        self.assertRegex(self.text, r"proxy_ssl_server_name\s+on\s*;")
        self.assertRegex(self.text, r"proxy_ssl_protocols\s+TLSv1\.2\s+TLSv1\.3\s*;")

    def test_a_basic_auth_password_is_not_passed_on_to_the_static_backend(self):
        # nginx forwards the client's Authorization header by default, also after auth_basic has checked it at this proxy; the
        # static site never needs it, and the backend must not receive a credential that was meant for the proxy
        self.assertRegex(self.text, r'proxy_set_header\s+Authorization\s+""\s*;')
        self.assertEqual(len(re.findall(r"\blocation\s", self.text)), 1, "the example has the one location block it is tested against")
        location = self.text[self.text.index("location /"):]
        self.assertLess(location.index("proxy_pass"), location.index("Authorization"), "set in the location that proxies the request")

    def test_it_lets_only_the_readers_own_clients_in_and_fails_closed_until_they_are_named(self):
        # With no login in the app, the proxy is where "who may use this" is decided. `deny all;` inside limit_except only
        # concerns the methods; the client allow-list must be outside it.
        outside = re.sub(r"limit_except\s+GET\s*\{[^}]*\}", "", self.text)
        self.assertRegex(outside, r"allow\s+<client-network>\s*;")
        self.assertRegex(outside, r"deny\s+all\s*;")
        allow_at = re.search(r"allow\s+<client-network>", outside).start()
        deny_at = re.search(r"deny\s+all\s*;", outside).start()
        self.assertLess(allow_at, deny_at, "allow comes before the final deny")
        self.assertIn("auth_basic", self.raw, "a login is shown as the alternative")

    def test_every_other_file_agrees_that_the_proxy_should_check_the_certificate(self):
        for name in ("README.md", ".env.example", "deploy/nginx-docker.conf", "scripts/make-cert.sh"):
            if name == ".env.example" and os.environ.get("IN_IMAGE_BUILD"):
                continue   # not copied into the image (the Dockerfile names the files it needs)
            text = (ROOT / name).read_text(encoding="utf-8")
            flat = " ".join(text.split())
            for stale in (r"need not verify", r"does not have to verify", r"does NOT check the certificate",
                          r"self-signed (one |certificate )?(is|are) (fine|enough|sufficient|ok)", r"only (has )?to encrypt the hop"):
                self.assertIsNone(re.search(stale, flat, re.I), f"{name} still says the proxy need not check the certificate: {stale!r}")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("proxy_ssl_verify on", readme)
        self.assertIn("proxy_ssl_name uk-vote-map.internal", readme)

    def test_only_get_is_passed_on_and_the_forwarded_address_is_overwritten_never_appended(self):
        self.assertRegex(self.text, r"limit_except\s+GET\s*\{\s*deny\s+all;\s*\}")
        self.assertRegex(self.text, r"proxy_set_header\s+X-Forwarded-For\s+\$remote_addr\s*;")
        self.assertNotIn("$proxy_add_x_forwarded_for", self.text)

    def test_the_gateway_does_not_replace_the_apps_own_security_headers(self):
        self.assertNotIn("add_header", self.text, "the app sends them; adding here could duplicate or change them")
        self.assertNotIn("proxy_hide_header", self.text)

    def test_the_placeholders_are_the_only_things_left_to_fill_in(self):
        self.assertEqual(sorted(set(re.findall(r"<([a-z-]+)>", self.text))), ["client-network", "pi-lan-ip", "public-name"])


if __name__ == "__main__":
    unittest.main()
